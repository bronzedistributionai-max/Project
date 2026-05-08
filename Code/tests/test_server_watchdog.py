"""Step 17: ServerWatchdog tests (B.1, F-11, R9-2)."""

import pytest

from utils import server_watchdog
from utils.app_config import APP_VERSION
from utils.setting_keys import Events


class _FakeApi:
    def __init__(self) -> None:
        self.responses: list = []
        self.dispatch_enabled = True

    def health(self, timeout=5.0):
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def set_dispatch_enabled(self, enabled):
        self.dispatch_enabled = enabled


@pytest.fixture
def collected_events(monkeypatch):
    events: list[tuple[str, dict | None]] = []

    def fake_publish(name, payload=None):
        events.append((name, payload))

    import utils.event_bus as eb
    monkeypatch.setattr(eb, "publish", fake_publish)
    return events


def test_two_failures_trigger_unreachable(collected_events):
    api = _FakeApi()
    api.responses = [ConnectionError("x"), ConnectionError("y")]
    w = server_watchdog.ServerWatchdog(api_client=api, failure_threshold=2)
    w.tick()
    assert (Events.SERVER_UNREACHABLE, None) not in collected_events
    w.tick()
    assert (Events.SERVER_UNREACHABLE, None) in collected_events
    assert w.is_unreachable is True


def test_recovery_publishes_reconnected(collected_events):
    api = _FakeApi()
    api.responses = [
        ConnectionError("x"), ConnectionError("y"),
        {"status": "ok", "version": APP_VERSION},
    ]
    w = server_watchdog.ServerWatchdog(api_client=api, failure_threshold=2)
    w.tick(); w.tick()
    collected_events.clear()
    w.tick()
    assert (Events.SERVER_RECONNECTED, None) in collected_events
    assert w.is_unreachable is False


def test_version_mismatch_publishes_and_disables_dispatch(collected_events):
    api = _FakeApi()
    api.responses = [{"status": "ok", "version": "9.9.9"}]
    w = server_watchdog.ServerWatchdog(api_client=api)
    w.tick()
    names = {e for e, _ in collected_events}
    assert Events.VERSION_MISMATCH in names
    assert Events.RPC_DISABLED in names
    assert api.dispatch_enabled is False
    assert w.is_version_mismatch is True


def test_version_recovery_publishes_rpc_enabled(collected_events):
    api = _FakeApi()
    api.responses = [
        {"status": "ok", "version": "9.9.9"},
        {"status": "ok", "version": APP_VERSION},
    ]
    w = server_watchdog.ServerWatchdog(api_client=api)
    w.tick()
    collected_events.clear()
    w.tick()
    names = {e for e, _ in collected_events}
    assert Events.RPC_ENABLED in names
    assert api.dispatch_enabled is True
    assert w.is_version_mismatch is False


def test_probe_timeout_threads_through_to_health_call():
    """Configurability audit (L4): the probe timeout passed to the
    constructor must reach the underlying ``health()`` call. Without
    this, a slow-but-alive server keeps tripping the 5 s default and
    pinging the UI with bogus ``SERVER_UNREACHABLE`` banners."""
    captured: dict = {}

    class _RecordingApi(_FakeApi):
        def health(self, timeout=5.0):
            captured['timeout'] = timeout
            return {"status": "ok", "version": APP_VERSION}

    api = _RecordingApi()
    w = server_watchdog.ServerWatchdog(
        api_client=api,
        probe_timeout_seconds=12.5,
    )
    w.tick()
    assert captured.get('timeout') == 12.5, (
        f"configured probe_timeout not forwarded — got {captured!r}"
    )


def test_set_dispatch_failure_defers_mismatch_transition(collected_events):
    """Hardening (Snake.md 3.14): if the dispatch flip fails, the
    transition must NOT be committed — a retry on the next tick must
    re-attempt the flip. Otherwise a single transient failure would
    leave the client happily sending incompatible payloads to a
    wrong-version server for the rest of the session (silent data-
    corruption risk)."""
    flaky_calls = [0]

    class _FlakyApi(_FakeApi):
        def set_dispatch_enabled(self, enabled):
            flaky_calls[0] += 1
            if flaky_calls[0] == 1:
                raise RuntimeError('transient flip failure')
            self.dispatch_enabled = enabled

    api = _FlakyApi()
    # Two ticks with mismatch — first flip fails, second succeeds.
    api.responses = [
        {"status": "ok", "version": "9.9.9"},
        {"status": "ok", "version": "9.9.9"},
    ]
    w = server_watchdog.ServerWatchdog(api_client=api)

    w.tick()  # attempt 1 — flip raises, no transition committed
    names_after_tick1 = {e for e, _ in collected_events}
    assert Events.VERSION_MISMATCH not in names_after_tick1
    assert Events.RPC_DISABLED not in names_after_tick1
    assert w.is_version_mismatch is False
    assert api.dispatch_enabled is True  # still enabled — flip did not land

    w.tick()  # attempt 2 — flip succeeds, transition commits
    names_after_tick2 = {e for e, _ in collected_events}
    assert Events.VERSION_MISMATCH in names_after_tick2
    assert Events.RPC_DISABLED in names_after_tick2
    assert w.is_version_mismatch is True
    assert api.dispatch_enabled is False


def test_set_dispatch_failure_on_recovery_defers_transition(collected_events):
    """Same hardening for the opposite edge: recovery from a mismatch
    must not be announced until dispatch is actually re-enabled."""
    flaky_calls = [0]

    class _FlakyApi(_FakeApi):
        def set_dispatch_enabled(self, enabled):
            flaky_calls[0] += 1
            # First disable succeeds; first re-enable fails; second re-enable
            # succeeds.
            if enabled and flaky_calls[0] == 2:
                raise RuntimeError('transient flip failure')
            self.dispatch_enabled = enabled

    api = _FlakyApi()
    api.responses = [
        {"status": "ok", "version": "9.9.9"},       # enter mismatch
        {"status": "ok", "version": APP_VERSION},   # try recover — fails
        {"status": "ok", "version": APP_VERSION},   # try recover — succeeds
    ]
    w = server_watchdog.ServerWatchdog(api_client=api)

    w.tick()  # mismatch committed
    collected_events.clear()

    w.tick()  # recovery attempt fails → no RPC_ENABLED, still mismatched
    names_after_failed = {e for e, _ in collected_events}
    assert Events.RPC_ENABLED not in names_after_failed
    assert w.is_version_mismatch is True
    assert api.dispatch_enabled is False

    w.tick()  # recovery succeeds → RPC_ENABLED published
    names_after_success = {e for e, _ in collected_events}
    assert Events.RPC_ENABLED in names_after_success
    assert w.is_version_mismatch is False
    assert api.dispatch_enabled is True


def test_unreachable_then_recovery_no_double_publish(collected_events):
    api = _FakeApi()
    api.responses = [
        ConnectionError("x"), ConnectionError("y"),  # → unreachable
        {"status": "ok", "version": APP_VERSION},    # → reconnected
        {"status": "ok", "version": APP_VERSION},    # → no event
    ]
    w = server_watchdog.ServerWatchdog(api_client=api, failure_threshold=2)
    w.tick(); w.tick(); w.tick(); w.tick()
    unreachable_count = sum(1 for e, _ in collected_events if e == Events.SERVER_UNREACHABLE)
    reconnected_count = sum(1 for e, _ in collected_events if e == Events.SERVER_RECONNECTED)
    assert unreachable_count == 1
    assert reconnected_count == 1
