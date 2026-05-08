"""Step 10: verify modules.logic uses write_lock around mark_notified_batch
and unmark_notified_batch (F-9 / R3-1).

F-001: write_lock is now acquired by the OUTER ``get_cases_to_notify``
*before* ``acquire_cycle_lock`` to honour the documented lock-ordering
contract in ``utils/write_lock.py`` (write_lock → cycle_lock). The
inner ``with write_lock:`` blocks inside ``_run_cycle_locked`` were the
inverse-order half of an AB/BA deadlock against ``main._daily_reset``
and have been removed; the RLock semantics meant they were no-ops for
the same thread anyway. The test updates verify the new contract.
"""

from utils import write_lock as wl


def test_logic_imports_write_lock():
    import modules.logic as logic
    # The module imports the same shared lock object
    assert logic.write_lock is wl.write_lock


def test_get_cases_to_notify_wraps_writes_under_lock():
    """F-001: write_lock must be the OUTERMOST lock — acquired before
    cycle_lock — and the inner cycle critical section must reference
    both notification writers it serializes."""
    import inspect
    import modules.logic as logic
    src = inspect.getsource(logic.get_cases_to_notify)
    # write_lock is acquired BEFORE acquire_cycle_lock (outer-first)
    assert "with write_lock:" in src
    assert "acquire_cycle_lock" in src
    # The relative order must be write_lock first.
    wl_idx = src.index("with write_lock:")
    cl_idx = src.index("acquire_cycle_lock")
    assert wl_idx < cl_idx, (
        "F-001: write_lock must be acquired BEFORE cycle_lock per the "
        "documented ordering contract in utils/write_lock.py"
    )
    # And the cycle body still references both writers.
    cycle_src = inspect.getsource(logic._run_cycle_locked)
    assert "mark_notified_batch" in cycle_src
    assert "unmark_notified_batch" in cycle_src


def test_main_wraps_atomic_reset_under_lock():
    import re
    from pathlib import Path
    src = Path(__file__).resolve().parent.parent.joinpath("main.py").read_text(encoding="utf-8")
    assert re.search(
        r"with\s+_wl\s*:\s*\n\s*cases_db\.atomic_reset_notified", src
    ), "main.py daily reset must hold write_lock"


def test_scheduler_wraps_history_cleanup_under_lock():
    """F-004 moved history log cleanup out of main._daily_reset and into
    scheduler._run_history_cleanup so large DELETE operations do not
    freeze the UI thread. The same write_lock contract must still be
    enforced in the new home — this test guards the contract at its
    current location (previously the assertion pointed at main.py where
    the code no longer lives, and drifted into a permanent red mark)."""
    import inspect
    from modules import scheduler
    src = inspect.getsource(scheduler._run_history_cleanup)
    # write_lock must wrap the cleanup call so the DELETE does not
    # interleave with other writers.
    assert "with write_lock" in src, (
        'scheduler._run_history_cleanup must acquire write_lock before '
        'calling history_db.cleanup_old_records'
    )
    assert "cleanup_old_records" in src
