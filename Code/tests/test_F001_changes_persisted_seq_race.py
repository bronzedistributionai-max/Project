"""F-001 (audit fix): /changes must wake on _persisted_seq, not _change_seq.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
Pre-fix, ``record_change()`` incremented ``_change_seq`` BEFORE the disk
write and BEFORE appending the entry to ``_change_log``. The /changes
long-poll loop checked ``_change_seq > since``; it could wake up the
moment the seq was allocated, build the response snapshot, and return
``seq=N`` paired with a ``changes`` list that did NOT yet contain the
matching entry. The client then committed ``_last_seq = N`` and asked
``since=N`` on the next poll — silently skipping the entry whose append
landed milliseconds later.

Symptom: cross-client desynchronization that only manifested after a
specific timing window. No exception, no log warning — the change just
vanished from one client's stream while every other client received it
correctly.

Post-fix invariant: ``/changes`` reads ``_persisted_seq`` (advanced only
AFTER ``_change_log.append`` runs under ``_changes_cv``). Observing
``_persisted_seq > since`` therefore guarantees the matching entry is
present in the snapshot built immediately below.

If a future refactor reverts the wait loop or the response snapshot to
read ``_change_seq`` instead of ``_persisted_seq``, this test trips on
the same exact race the audit captured — silent change loss never gets
to ship again.

The mid-flight stall is simulated by monkey-patching ``_persist_change``
to block on a ``threading.Event`` so the window between
``_change_seq += 1`` and ``_change_log.append(entry)`` is wide enough
to query /changes deterministically.
"""

from __future__ import annotations

import threading
import time

import pytest
from fastapi.testclient import TestClient

from server import rpc_app


@pytest.fixture
def changes_env():
    rpc_app.configure("ch-token-f001")
    rpc_app.set_init_error(None)
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        # F-001: also reset _persisted_seq so cross-test state cannot
        # mask a regression in the new visibility cursor.
        rpc_app._persisted_seq = 0
        rpc_app._change_log.clear()
    with rpc_app._presence_lock:
        rpc_app._editing.clear()
    tc = TestClient(rpc_app.app)
    tc.__enter__()
    yield tc
    tc.__exit__(None, None, None)
    rpc_app.configure("")


def _hdr() -> dict[str, str]:
    return {"Authorization": "Bearer ch-token-f001"}


def test_F001_changes_does_not_skip_entry_during_persist_window(
    changes_env, monkeypatch,
):
    """Long-poll wakes only AFTER _change_log.append, not after seq allocation.

    Pre-fix: ``/changes`` wakes on ``_change_seq``; observing ``seq=1``
    paired with an empty/short ``changes`` list lets the client advance
    its cursor past an entry it never received.

    Post-fix: ``/changes`` wakes on ``_persisted_seq``; the snapshot is
    guaranteed to include every entry up to the returned ``seq``.
    """
    persist_started = threading.Event()
    release_persist = threading.Event()

    real_persist_change = rpc_app._persist_change

    def slow_persist_change(entry: dict) -> None:
        # Signal that we are inside the window between `_change_seq += 1`
        # and `_change_log.append(entry)` — the long-poll reader can fire
        # /changes here and we want it to either wait or return the
        # entry, NOT advance past it with empty `changes`.
        persist_started.set()
        # Wait until the test allows us to finish persisting + appending.
        # 5s budget so a stuck CI never hangs the suite indefinitely.
        if not release_persist.wait(timeout=5.0):
            raise RuntimeError(
                "F-001 test: release_persist not set within 5s — "
                "test orchestration broken"
            )
        return real_persist_change(entry)

    monkeypatch.setattr(rpc_app, "_persist_change", slow_persist_change)

    polled_response: list[dict] = []

    def writer() -> None:
        rpc_app.record_change(kind="case_added", payload={"id": 1})

    def poller() -> None:
        # Wait until the writer is mid-persist so /changes has a chance
        # to observe the in-flight state.
        if not persist_started.wait(timeout=5.0):
            polled_response.append(
                {"_test_error": "writer never entered _persist_change"}
            )
            return
        # Long-poll with timeout=2s. Pre-fix this wakes immediately on
        # _change_seq=1 and returns {seq: 1, changes: []} BEFORE the
        # writer's append runs. Post-fix it blocks until release_persist
        # lets the writer finish, _persisted_seq advances to 1, and the
        # snapshot returns {seq: 1, changes: [entry]}.
        r = changes_env.get(
            "/changes?since=0&timeout=2", headers=_hdr(),
        )
        polled_response.append(r.json())

    write_thread = threading.Thread(target=writer, name="f001-writer")
    poll_thread = threading.Thread(target=poller, name="f001-poller")
    write_thread.start()
    poll_thread.start()

    # Give the poller a moment to enter the wait loop while persist is
    # blocked. Then release the writer.
    time.sleep(0.2)
    release_persist.set()

    write_thread.join(timeout=5.0)
    poll_thread.join(timeout=5.0)
    assert not write_thread.is_alive(), "writer hung"
    assert not poll_thread.is_alive(), "poller hung"
    assert polled_response, "poller never produced a response"

    body = polled_response[0]
    assert "_test_error" not in body, body["_test_error"]

    # Post-fix invariant: if /changes returned seq >= 1, it MUST also
    # have included the matching entry in `changes`. Pre-fix this
    # assertion fails because seq=1 is paired with changes=[].
    if body["seq"] >= 1:
        assert body["changes"], (
            f"F-001 REGRESSION: /changes returned advanced seq={body['seq']} "
            f"but `changes` list is empty. The client would commit cursor "
            f"to {body['seq']} and silently skip the missing entry on the "
            f"next poll. Snapshot body: {body!r}"
        )
        # And the entry actually present must match the seq we advanced to.
        seqs_in_changes = [c["seq"] for c in body["changes"]]
        assert body["seq"] in seqs_in_changes, (
            f"F-001 REGRESSION: returned seq={body['seq']} is not present "
            f"in changes seqs {seqs_in_changes}. Cursor would advance past "
            f"a missing entry."
        )


def test_F001_persisted_seq_invariant_after_record_change(changes_env):
    """After record_change returns, _persisted_seq == _change_seq."""
    seq = rpc_app.record_change(kind="case_added", payload={"id": 7})
    with rpc_app._changes_lock:
        assert rpc_app._persisted_seq == seq, (
            f"F-001: _persisted_seq ({rpc_app._persisted_seq}) did not "
            f"advance to record_change return value ({seq}) — the "
            f"_append_change / record_change visibility-cursor bump is "
            f"missing."
        )
        assert rpc_app._change_seq == seq, "sanity: allocator seq tracked"


def test_F001_current_change_seq_returns_persisted_not_allocated(
    changes_env, monkeypatch,
):
    """current_change_seq() must return the visibility cursor, not the allocator.

    Pre-fix it returned _change_seq under _persist_lock — which let
    callers observe a value pointing at an entry that was on disk but
    not yet visible in /changes. Post-fix it returns _persisted_seq
    under _changes_lock; by construction _persisted_seq <= _change_seq
    and equality only holds AFTER append.
    """
    # Simulate a stuck persist so _change_seq advances but _persisted_seq
    # stays behind. Then verify current_change_seq() reports the latter.
    inside_persist = threading.Event()
    finish_persist = threading.Event()

    real = rpc_app._persist_change

    def stalled(entry):
        inside_persist.set()
        if not finish_persist.wait(timeout=5.0):
            raise RuntimeError("test orchestration broken")
        return real(entry)

    monkeypatch.setattr(rpc_app, "_persist_change", stalled)

    seqs_during_window: list[tuple[int, int]] = []

    def writer():
        rpc_app.record_change(kind="case_added", payload={"id": 99})

    t = threading.Thread(target=writer, daemon=True)
    t.start()

    assert inside_persist.wait(timeout=5.0), "writer never entered persist"

    # Sample inside the window: _change_seq has advanced to 1 (because
    # `_change_seq += 1` ran inside the inner with-block before
    # _persist_change was invoked), but _persisted_seq must still be 0
    # because _change_log.append has not yet run.
    with rpc_app._changes_lock:
        sampled_alloc = rpc_app._change_seq
        sampled_visible = rpc_app._persisted_seq
    seqs_during_window.append((sampled_alloc, sampled_visible))

    # current_change_seq() must report the VISIBLE one (0), not the
    # allocated one (1). Pre-fix returned 1 — callers using this for
    # /changes long-poll cursors would skip the not-yet-visible entry.
    assert rpc_app.current_change_seq() == sampled_visible, (
        f"F-001 REGRESSION: current_change_seq() returned the allocator "
        f"({rpc_app.current_change_seq()}) instead of the visibility "
        f"cursor ({sampled_visible}). Sampled (alloc, visible)="
        f"{seqs_during_window[0]}."
    )
    assert sampled_alloc == 1, "sanity: allocator advanced"
    assert sampled_visible == 0, "sanity: visibility cursor still 0 mid-persist"

    # Release the writer so the test fixture can clean up.
    finish_persist.set()
    t.join(timeout=5.0)
    assert not t.is_alive()

    # After the writer commits, both cursors converge.
    with rpc_app._changes_lock:
        assert rpc_app._change_seq == 1
        assert rpc_app._persisted_seq == 1
    assert rpc_app.current_change_seq() == 1
