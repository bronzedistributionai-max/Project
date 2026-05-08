"""Tests for the new exception classes added in Step 5."""

from utils import exceptions as exc


def test_optimistic_lock_default_flags():
    e = exc.OptimisticLockError()
    assert e.post_network_error is False
    assert e.changed_by is None
    assert e.changed_at is None


def test_optimistic_lock_post_network_flag():
    e = exc.OptimisticLockError("conflict", post_network_error=True)
    assert e.post_network_error is True
    assert "conflict" in str(e)


def test_optimistic_lock_actor_metadata():
    e = exc.OptimisticLockError(
        "conflict", changed_by="alice", changed_at="2026-04-09T10:00:00"
    )
    assert e.changed_by == "alice"
    assert e.changed_at == "2026-04-09T10:00:00"


def test_record_deleted_error():
    e = exc.RecordDeletedError("gone")
    assert isinstance(e, exc.AppError)
    assert "gone" in str(e)


def test_rpc_error_remote_class_field():
    e = exc.RPCError("server blew up", remote_class="WeirdError")
    assert e.remote_class == "WeirdError"
    assert isinstance(e, exc.AppError)
