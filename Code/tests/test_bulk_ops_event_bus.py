"""2026-04-23 — regression tests for data-layer event_bus publishes.

Root cause of the "Change Status / bulk Delete doesn't refresh server
UI when done from a client" bug: the UI-layer ``event_bus.publish``
only fired on the CALLER's process. In client mode the server's UI
never heard about the change.

Fix: ``cases_db.batch_update_field`` and ``cases_db.delete_cases_batch``
now publish from the data layer after commit, so the event fires on
WHATEVER process executed the DB write — server when the call came
via RPC, standalone when it came from a local UI.

These tests pin the contract: every bulk op MUST publish its event.
Without them a future refactor could silently remove the publish and
the original bug would regress with no visible test failure.
"""

from __future__ import annotations

from pathlib import Path
import tempfile

import pytest


@pytest.fixture
def fresh_db():
    """Isolated DB through the full migration chain."""
    from modules import database
    tmp = Path(tempfile.mkdtemp()) / 'bulk_event_bus.db'
    database.initialize(db_path=tmp)
    yield database
    try:
        database.close_all()
    except Exception:
        pass


@pytest.fixture
def captured_events(monkeypatch):
    """Capture every event_bus.publish call for this test."""
    from utils import event_bus
    captured: list[tuple[str, object]] = []
    real_publish = event_bus.publish

    def _spy(event, payload=None):
        captured.append((event, payload))
        return real_publish(event, payload)

    monkeypatch.setattr(event_bus, 'publish', _spy)
    return captured


# ── batch_update_field publishes CASE_UPDATED ─────────────────────────

def test_batch_update_field_publishes_case_updated(fresh_db, captured_events):
    from modules import cases_db
    from utils.setting_keys import Events

    # Seed two cases to update.
    id1 = cases_db.insert_case({
        'mark_text': 'A', 'app_no': '1', 'country': 'UAE',
        'exp_date_is_na': 1,
    })
    id2 = cases_db.insert_case({
        'mark_text': 'B', 'app_no': '2', 'country': 'UAE',
        'exp_date_is_na': 1,
    })
    # Reset the capture so the insert publishes don't confuse the assertion.
    captured_events.clear()

    # Perform the bulk update — use a field that exists post-v24.
    cases_db.batch_update_field([id1, id2], 'country', 'Jordan')

    assert any(ev == Events.CASE_UPDATED for ev, _ in captured_events), (
        f'batch_update_field did not publish CASE_UPDATED. '
        f'captured events: {captured_events}'
    )


def test_batch_update_field_zero_rows_does_not_publish(
    fresh_db, captured_events,
):
    """If the update touches zero rows (e.g. all ids were tombstones),
    the publish MUST be skipped. A no-op should not trigger a refresh."""
    from modules import cases_db
    from utils.setting_keys import Events

    captured_events.clear()
    count = cases_db.batch_update_field([99999], 'country', 'Nowhere')
    assert count == 0
    assert not any(ev == Events.CASE_UPDATED for ev, _ in captured_events), (
        f'Zero-row batch update published CASE_UPDATED anyway: '
        f'{captured_events}'
    )


# ── delete_cases_batch publishes CASE_DELETED ─────────────────────────

def test_delete_cases_batch_publishes_case_deleted(fresh_db, captured_events):
    from modules import cases_db
    from utils.setting_keys import Events

    id1 = cases_db.insert_case({
        'mark_text': 'DelA', 'app_no': '1', 'country': 'UAE',
        'exp_date_is_na': 1,
    })
    id2 = cases_db.insert_case({
        'mark_text': 'DelB', 'app_no': '2', 'country': 'UAE',
        'exp_date_is_na': 1,
    })
    captured_events.clear()

    cases_db.delete_cases_batch([id1, id2])

    assert any(ev == Events.CASE_DELETED for ev, _ in captured_events), (
        f'delete_cases_batch did not publish CASE_DELETED. '
        f'captured events: {captured_events}'
    )


def test_delete_cases_batch_zero_rows_does_not_publish(
    fresh_db, captured_events,
):
    from modules import cases_db
    from utils.setting_keys import Events

    captured_events.clear()
    count = cases_db.delete_cases_batch([99999])
    assert count == 0
    assert not any(ev == Events.CASE_DELETED for ev, _ in captured_events)


# ── Publish count — exactly once per successful op ────────────────────

def test_batch_update_field_publishes_exactly_once(
    fresh_db, captured_events,
):
    """The data-layer publish is the SINGLE source. If a UI-layer
    duplicate publish sneaks back in, the count will exceed 1 and
    standalone mode will see a double-reload flicker."""
    from modules import cases_db
    from utils.setting_keys import Events

    cid = cases_db.insert_case({
        'mark_text': 'X', 'app_no': 'Y', 'country': 'Z',
        'exp_date_is_na': 1,
    })
    captured_events.clear()

    cases_db.batch_update_field([cid], 'country', 'W')

    updates = [ev for ev, _ in captured_events if ev == Events.CASE_UPDATED]
    assert len(updates) == 1, (
        f'Expected exactly one CASE_UPDATED publish, got {len(updates)}: '
        f'{captured_events}'
    )
