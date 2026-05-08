"""Step 25 / R2-6: rpc.log handler is separate from app.log.

Also covers F-002/F-003 unification (2026-04-22) — ``setup_logging``
now fails loud under the same policy as ``ensure_dirs``:

  * LOGS_DIR creation failure → ``LoggingSetupError(kind='logs_dir')``
  * File handler failure AND stderr unavailable (frozen console=False +
    locked app.log) → ``LoggingSetupError(kind='no_handlers')``
  * File handler failure WITH stderr available → degraded-but-observable
    (stderr fallback keeps the console handler alive; setup returns
    normally).
"""

import logging
from pathlib import Path

import pytest

from utils import logger as app_logger


def _reset_logging_state():
    """Tear down root + rpc logger handlers so each test starts fresh.

    ``setup_logging`` latches ``_logger_initialized=True`` on success;
    without resetting both the handlers list and the sentinel, a second
    call to setup_logging within the same test process is a no-op and
    the test scenarios never actually run.
    """
    root = logging.getLogger()
    saved_root = root.handlers[:]
    rpc_log = logging.getLogger("rpc")
    saved_rpc = rpc_log.handlers[:]
    root.handlers.clear()
    rpc_log.handlers.clear()
    app_logger._logger_initialized = False
    return saved_root, saved_rpc


def _restore_logging_state(saved_root, saved_rpc):
    root = logging.getLogger()
    rpc_log = logging.getLogger("rpc")
    root.handlers[:] = saved_root
    rpc_log.handlers[:] = saved_rpc
    app_logger._logger_initialized = True


def test_rpc_log_path_distinct():
    assert app_logger.RPC_LOG_PATH != app_logger.LOG_PATH
    assert app_logger.RPC_LOG_PATH.name == "rpc.log"


def test_rpc_format_includes_thread_name():
    assert "%(threadName)" in app_logger.RPC_LOG_FORMAT


def test_rpc_logger_does_not_propagate(monkeypatch, tmp_path):
    """After setup, the 'rpc' logger should NOT propagate to root."""
    saved_root, saved_rpc = _reset_logging_state()
    try:
        app_logger.setup_logging()
        rpc_log = logging.getLogger("rpc")
        assert rpc_log.propagate is False
        assert any(
            isinstance(h, logging.handlers.RotatingFileHandler)
            for h in rpc_log.handlers
        )
    finally:
        _restore_logging_state(saved_root, saved_rpc)


def test_rpc_max_size_larger_than_app_log():
    assert app_logger.RPC_MAX_LOG_SIZE > app_logger.MAX_LOG_SIZE


# ── F-002/F-003 unification (2026-04-22) — fail-loud setup_logging ──────

def test_setup_logging_raises_on_logs_dir_creation_failure(monkeypatch, tmp_path):
    """Pre-fix: ``LOGS_DIR.mkdir`` was unwrapped; any OSError propagated
    out of ``main()`` uncaught and — in frozen ``console=False`` builds —
    vanished into a null stderr, giving the user a silent process death.
    Post-fix: the mkdir is wrapped and raises
    :class:`app_logger.LoggingSetupError` with ``kind='logs_dir'`` so the
    caller can surface a native MessageBoxW + ``sys.exit(1)`` instead.
    """
    saved_root, saved_rpc = _reset_logging_state()
    try:
        fake_logs_dir = tmp_path / "base" / "logs"
        monkeypatch.setattr(app_logger, "LOGS_DIR", fake_logs_dir)

        real_mkdir = Path.mkdir

        def _raising_mkdir(self, *a, **kw):
            if Path(self).resolve() == fake_logs_dir.resolve():
                raise PermissionError("simulated LOCALAPPDATA read-only overlay")
            return real_mkdir(self, *a, **kw)

        monkeypatch.setattr(Path, "mkdir", _raising_mkdir)

        with pytest.raises(app_logger.LoggingSetupError) as excinfo:
            app_logger.setup_logging()

        assert excinfo.value.kind == "logs_dir"
        assert excinfo.value.path is not None
        assert excinfo.value.path.resolve() == fake_logs_dir.resolve()
        assert isinstance(excinfo.value.__cause__, PermissionError)
    finally:
        _restore_logging_state(saved_root, saved_rpc)


def test_setup_logging_raises_when_no_handler_can_be_attached(monkeypatch, tmp_path):
    """Pre-fix: file-handler failure with ``sys.stderr=None`` left the
    root logger EMPTY — the app ran completely blind and every
    subsequent ``logger.info/warning/critical`` silently evaporated. A
    support ticket from such a build would have zero log evidence.

    Post-fix: after all handler-attachment attempts, if the root logger
    still has no handlers we refuse to continue (``kind='no_handlers'``).
    """
    saved_root, saved_rpc = _reset_logging_state()
    saved_stderr = app_logger.sys.stderr
    try:
        # Redirect LOGS_DIR into tmp_path so the mkdir succeeds cleanly
        # and only the handler-attachment step is what fails.
        fake_logs_dir = tmp_path / "logs"
        monkeypatch.setattr(app_logger, "LOGS_DIR", fake_logs_dir)
        monkeypatch.setattr(
            app_logger, "LOG_PATH", fake_logs_dir / "app.log",
        )
        monkeypatch.setattr(
            app_logger, "RPC_LOG_PATH", fake_logs_dir / "rpc.log",
        )

        # Force file+RPC handler construction to raise — simulating a
        # locked app.log under AV scan or an NTFS permission quirk.
        class _BrokenHandler:
            def __init__(self, *a, **kw):
                raise PermissionError("simulated handler lock")

        monkeypatch.setattr(
            app_logger, "_RetryRotatingFileHandler", _BrokenHandler,
        )

        # Frozen ``console=False`` build → no stderr. With no stderr AND
        # no file handler, the root logger ends up empty — exactly the
        # blind-app scenario the invariant is meant to catch.
        monkeypatch.setattr(app_logger.sys, "stderr", None)

        with pytest.raises(app_logger.LoggingSetupError) as excinfo:
            app_logger.setup_logging()

        assert excinfo.value.kind == "no_handlers"
        # The invariant the message advertises.
        assert "blind" in str(excinfo.value).lower()
    finally:
        app_logger.sys.stderr = saved_stderr
        _restore_logging_state(saved_root, saved_rpc)


def test_setup_logging_keeps_app_alive_when_stderr_is_available(
    monkeypatch, tmp_path, capsys,
):
    """File-handler failure WITH stderr available is the best-effort
    branch: the app keeps starting via the console handler (attached
    from ``sys.stderr``). A transient AV lock on app.log must not
    convert into a startup abort — only BLIND (no handler at all)
    aborts.

    This test pins the "degraded but observable" path so a future
    tightening that escalates every file-handler miss to fatal cannot
    land without an explicit test update and deliberate decision.
    """
    saved_root, saved_rpc = _reset_logging_state()
    try:
        fake_logs_dir = tmp_path / "logs"
        monkeypatch.setattr(app_logger, "LOGS_DIR", fake_logs_dir)
        monkeypatch.setattr(
            app_logger, "LOG_PATH", fake_logs_dir / "app.log",
        )
        monkeypatch.setattr(
            app_logger, "RPC_LOG_PATH", fake_logs_dir / "rpc.log",
        )

        class _BrokenHandler:
            def __init__(self, *a, **kw):
                raise PermissionError("simulated AV lock on app.log")

        monkeypatch.setattr(
            app_logger, "_RetryRotatingFileHandler", _BrokenHandler,
        )

        # stderr STAYS available — this is the degraded-but-observable
        # branch. Must NOT raise.
        app_logger.setup_logging()

        root = logging.getLogger()
        # The console handler (attached only when stderr is available)
        # keeps the root logger non-empty, satisfying the "at least one
        # observable path" invariant.
        assert root.handlers, (
            "console handler should have been attached as a fallback "
            "when file/rpc handlers failed but stderr is available"
        )
        # The file handler failure is surfaced via stderr — a support
        # engineer scanning captured output can still see why app.log
        # is missing.
        captured = capsys.readouterr()
        assert "Failed to create file handler" in captured.err
    finally:
        _restore_logging_state(saved_root, saved_rpc)


def test_logging_setup_error_is_runtime_not_os_error():
    """Defensive: ``LoggingSetupError`` is a ``RuntimeError`` subclass,
    NOT an ``OSError``. Upstream ``except OSError:`` handlers in
    unrelated code paths must NOT accidentally catch this class and
    silently fall through to "continue in degraded state" — F-002/F-003
    is the SAME pattern we just closed; widening the catch surface
    would reintroduce it here.
    """
    err = app_logger.LoggingSetupError(kind="logs_dir", path=Path("/x"), original=OSError("nope"))
    assert isinstance(err, RuntimeError)
    assert not isinstance(err, OSError)
