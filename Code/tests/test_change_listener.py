"""Step 32: change_listener client-side smoke tests (no real server)."""

from utils import change_listener


def test_not_started_in_non_client_mode(monkeypatch):
    monkeypatch.setattr(change_listener, "_is_client_mode", lambda: False)
    change_listener.start()
    assert change_listener.is_running() is False


def test_get_last_seq_starts_at_zero():
    assert change_listener.get_last_seq() == 0


def test_stop_is_idempotent():
    change_listener.stop()
    change_listener.stop()  # second call no-op
