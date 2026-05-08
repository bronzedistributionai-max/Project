"""Step 16: main.py role branching (R4-13, R9-4)."""

import importlib
import json
import logging
import subprocess

import pytest

from utils import app_config
from utils import sentry_setup


@pytest.fixture(autouse=True)
def _reset_config():
    app_config.reset_for_tests()
    yield
    app_config.reset_for_tests()


def test_resolve_role_defaults_to_standalone(monkeypatch, tmp_path):
    monkeypatch.setattr(app_config, "exists", lambda: False)
    import importlib
    import main
    importlib.reload(main)
    role = main._resolve_role()
    assert role == "standalone"


def test_early_install_without_config_marks_explicit_skip(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("TRADEM_SKIP_EARLY_CLIENT_INSTALL", raising=False)
    monkeypatch.setattr(app_config, "exists", lambda: False)
    import main
    importlib.reload(main)
    assert main._EARLY_ROLE == "standalone"
    assert main._EARLY_INSTALL_OUTCOME == "skipped:no-config-yet"


def test_maybe_initialize_sentry_defers_without_config(monkeypatch):
    monkeypatch.setattr(app_config, "exists", lambda: False)
    sentry_setup._enabled = False
    import main
    importlib.reload(main)
    assert main._maybe_initialize_sentry() == "deferred:no-config-yet"


def test_maybe_initialize_sentry_defers_on_config_error(monkeypatch):
    monkeypatch.setattr(app_config, "exists", lambda: True)
    monkeypatch.setattr(
        app_config,
        "load",
        lambda: (_ for _ in ()).throw(app_config.ConfigError("bad config")),
    )
    sentry_setup._enabled = False
    import main
    importlib.reload(main)
    outcome = main._maybe_initialize_sentry()
    assert outcome.startswith("deferred:config-error:")


def test_maybe_initialize_sentry_initializes_when_enabled(monkeypatch):
    cfg = {
        "role": "standalone",
        "version": "1.0.0",
        "error_reporting_enabled": True,
        "sentry_dsn": "https://example.invalid/123",
    }
    monkeypatch.setattr(app_config, "exists", lambda: True)
    monkeypatch.setattr(app_config, "load", lambda: cfg)
    sentry_setup._enabled = False

    captured: dict[str, object] = {}

    def _fake_initialize(**kwargs):
        captured.update(kwargs)
        sentry_setup._enabled = True

    monkeypatch.setattr(sentry_setup, "initialize", _fake_initialize)

    import main
    importlib.reload(main)
    outcome = main._maybe_initialize_sentry()

    assert outcome == "initialized"
    assert captured["dsn"] == cfg["sentry_dsn"]
    assert captured["release"] == app_config.APP_VERSION
    assert "environment" in captured
    assert "user_identifier" in captured


def test_log_sentry_init_outcome_warns_on_failed_to_initialized_transition(monkeypatch, caplog):
    import main
    importlib.reload(main)

    main._SENTRY_INIT_LAST_OUTCOME = "failed:RuntimeError: boom"

    with caplog.at_level(logging.WARNING):
        main._log_sentry_init_outcome("initialized", phase="post-role")

    assert any(
        "after an earlier failed init in the same process" in record.getMessage()
        for record in caplog.records
    )


def test_resolve_role_reads_client(monkeypatch, tmp_path):
    # Token must be >= _MIN_TOKEN_LENGTH (32) — matches the fail-closed
    # validation added to app_config.load so an empty / tiny token in
    # app_config.json cannot silently disable RPC authentication.
    cfg = {
        "role": "client", "version": "1.0.0",
        "server_host": "127.0.0.1", "server_port": 8765,
        "token": "x" * 32,
        "files_root_unc": r"\\srv\TMFiles\case_files",
        "staging_unc": r"\\srv\TMFiles\_staging",
        "staging_local": "C:/TrademarkFiles/_staging",
    }
    p = tmp_path / "app_config.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr(app_config, "CONFIG_PATH", p)
    monkeypatch.setattr(app_config, "exists", lambda: True)
    import importlib
    import main
    importlib.reload(main)
    role = main._resolve_role()
    assert role == "client"


def test_invalid_role_exits_with_dialog(monkeypatch, tmp_path):
    cfg = {"role": "cleint", "version": "1.0.0"}
    p = tmp_path / "app_config.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr(app_config, "CONFIG_PATH", p)
    monkeypatch.setattr(app_config, "exists", lambda: True)

    import importlib
    import main
    importlib.reload(main)

    # Suppress the QMessageBox so the test does not freeze
    monkeypatch.setattr(main.QMessageBox, "critical", lambda *a, **k: None)

    with pytest.raises(SystemExit):
        main._resolve_role()


def test_load_rejects_empty_token_for_server_role(tmp_path):
    """Fail-closed token validation: ``role=server`` with an empty or
    missing token must refuse to load instead of silently disabling
    authentication at the RPC layer. The wizard always generates a
    ``secrets.token_urlsafe(32)`` token; any shorter value on disk is
    a tampering / typo signal and must halt startup."""
    for bad_token in ("", "x" * 8, None):
        cfg = {
            "role": "server", "version": "1.0.0",
            "bind_host": "127.0.0.1", "bind_port": 8765,
            "files_root_local": "C:/TrademarkFiles/case_files",
            "files_root_unc": r"\\srv\TMFiles\case_files",
            "staging_local": "C:/TrademarkFiles/_staging",
            "staging_unc": r"\\srv\TMFiles\_staging",
        }
        if bad_token is not None:
            cfg["token"] = bad_token
        p = tmp_path / f"bad_{bad_token!r}.json"
        p.write_text(json.dumps(cfg), encoding="utf-8")
        with pytest.raises(app_config.ConfigError) as excinfo:
            app_config.load(path=p)
        assert "token" in str(excinfo.value).lower(), (
            f"ConfigError message should mention 'token' for bad_token={bad_token!r}"
        )


def test_load_rejects_empty_token_for_client_role(tmp_path):
    """Same fail-closed check for client mode: a truncated token on disk
    would cause the client to retry RPC forever against a server that
    keeps returning 401; better to refuse to start."""
    cfg = {
        "role": "client", "version": "1.0.0",
        "server_host": "127.0.0.1", "server_port": 8765,
        "token": "",
        "files_root_unc": r"\\srv\TMFiles\case_files",
        "staging_unc": r"\\srv\TMFiles\_staging",
        "staging_local": "C:/TrademarkFiles/_staging",
    }
    p = tmp_path / "empty_token.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(app_config.ConfigError):
        app_config.load(path=p)


def test_load_accepts_standalone_without_token(tmp_path):
    """Standalone has no RPC surface — an absent token is valid and
    must not be rejected by the fail-closed check."""
    cfg = {"role": "standalone", "version": "1.0.0"}
    p = tmp_path / "standalone.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    # Must not raise.
    loaded = app_config.load(path=p)
    assert loaded["role"] == "standalone"


def test_resolve_role_restart_resets_pyinstaller_environment(monkeypatch):
    """Frozen auto-restart must spawn a fresh top-level onefile instance.

    Without ``PYINSTALLER_RESET_ENVIRONMENT=1``, a restarted PyInstaller
    onefile child can inherit the parent's private ``_PYI_*`` state and keep
    importing from the parent's temporary ``_MEI...`` extraction after the
    parent exits and deletes it.
    """
    exists_calls = {"count": 0}

    def _fake_exists():
        exists_calls["count"] += 1
        return exists_calls["count"] >= 2

    cfg = {
        "role": "client", "version": "1.0.0",
        "server_host": "127.0.0.1", "server_port": 8765,
        "token": "x" * 32,
        "files_root_unc": r"\\srv\TMFiles\case_files",
        "staging_unc": r"\\srv\TMFiles\_staging",
        "staging_local": "C:/TrademarkFiles/_staging",
    }

    monkeypatch.setattr(app_config, "exists", _fake_exists)
    monkeypatch.setattr(app_config, "load", lambda: cfg)
    monkeypatch.setattr(app_config, "invalidate_cache", lambda: None)

    import main
    importlib.reload(main)

    monkeypatch.setattr(main, "_show_first_run_wizard", lambda: True)
    monkeypatch.setattr(main.QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(main.QMessageBox, "critical", lambda *a, **k: None)
    monkeypatch.setattr(main, "_release_single_instance_lock", lambda: None)
    monkeypatch.setattr(main.os.path, "exists", lambda _p: False)
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setattr(main.sys, "executable", r"C:\fake\TrademarkMonitor.exe", raising=False)

    captured: dict[str, object] = {}

    class _FakeQProcess:
        def setProgram(self, program):
            captured["program"] = program

        def setArguments(self, args):
            captured["args"] = list(args)

        def setProcessEnvironment(self, env):
            captured["pyi_reset"] = env.value("PYINSTALLER_RESET_ENVIRONMENT")
            captured["late_wizard_restart"] = env.value(main._LATE_WIZARD_RESTART_ENV)

        def startDetached(self):
            return True, 4242

    import PyQt6.QtCore as QtCore
    monkeypatch.setattr(QtCore, "QProcess", _FakeQProcess)
    monkeypatch.setattr(
        main.os,
        "_exit",
        lambda code: (_ for _ in ()).throw(SystemExit(code)),
    )

    with pytest.raises(SystemExit) as excinfo:
        main._resolve_role()

    assert excinfo.value.code == 0
    assert captured["program"] == r"C:\fake\TrademarkMonitor.exe"
    assert captured["args"] == []
    assert captured["pyi_reset"] == "1"
    assert captured["late_wizard_restart"] == "1"


def test_restart_env_clears_late_wizard_restart_sentinel(monkeypatch):
    import main
    importlib.reload(main)

    monkeypatch.setenv(main._LATE_WIZARD_RESTART_ENV, "1")
    env = main._restart_env()

    assert main._LATE_WIZARD_RESTART_ENV not in env


def test_resolve_role_late_client_restart_is_informational(monkeypatch, caplog):
    exists_calls = {"count": 0}

    def _fake_exists():
        exists_calls["count"] += 1
        return exists_calls["count"] >= 2

    cfg = {
        "role": "client", "version": "1.0.0",
        "server_host": "127.0.0.1", "server_port": 8765,
        "token": "x" * 32,
        "files_root_unc": r"\\srv\TMFiles\case_files",
        "staging_unc": r"\\srv\TMFiles\_staging",
        "staging_local": "C:/TrademarkFiles/_staging",
    }

    monkeypatch.setattr(app_config, "exists", _fake_exists)
    monkeypatch.setattr(app_config, "load", lambda: cfg)
    monkeypatch.setattr(app_config, "invalidate_cache", lambda: None)

    import main
    importlib.reload(main)

    monkeypatch.setattr(main, "_show_first_run_wizard", lambda: True)
    monkeypatch.setattr(main.QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(main.QMessageBox, "critical", lambda *a, **k: None)
    monkeypatch.setattr(main, "_release_single_instance_lock", lambda: None)
    monkeypatch.setattr(main.os.path, "exists", lambda _p: False)
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setattr(main.sys, "executable", r"C:\fake\TrademarkMonitor.exe", raising=False)

    class _FakeQProcess:
        def setProgram(self, _program): pass
        def setArguments(self, _args): pass
        def setProcessEnvironment(self, _env): pass
        def startDetached(self):
            return True, 4242

    import PyQt6.QtCore as QtCore
    monkeypatch.setattr(QtCore, "QProcess", _FakeQProcess)
    monkeypatch.setattr(
        main.os,
        "_exit",
        lambda code: (_ for _ in ()).throw(SystemExit(code)),
    )

    with caplog.at_level(logging.INFO):
        with pytest.raises(SystemExit) as excinfo:
            main._resolve_role()

    assert excinfo.value.code == 0
    messages = [record.getMessage() for record in caplog.records]
    assert any(
        "First-run wizard saved client mode after module-load imports were already bound" in message
        for message in messages
    )
    assert not any(record.levelno >= logging.CRITICAL for record in caplog.records)


def test_resolve_role_second_late_client_restart_fails_loudly(monkeypatch, caplog):
    exists_calls = {"count": 0}

    def _fake_exists():
        exists_calls["count"] += 1
        return exists_calls["count"] >= 2

    cfg = {
        "role": "client", "version": "1.0.0",
        "server_host": "127.0.0.1", "server_port": 8765,
        "token": "x" * 32,
        "files_root_unc": r"\\srv\TMFiles\case_files",
        "staging_unc": r"\\srv\TMFiles\_staging",
        "staging_local": "C:/TrademarkFiles/_staging",
    }

    monkeypatch.setattr(app_config, "exists", _fake_exists)
    monkeypatch.setattr(app_config, "load", lambda: cfg)
    monkeypatch.setattr(app_config, "invalidate_cache", lambda: None)

    import main
    importlib.reload(main)

    monkeypatch.setenv(main._LATE_WIZARD_RESTART_ENV, "1")
    monkeypatch.setattr(main, "_show_first_run_wizard", lambda: True)
    monkeypatch.setattr(main.QMessageBox, "information", lambda *a, **k: None)

    dialogs = {"critical": 0}

    def _fake_critical(*_a, **_k):
        dialogs["critical"] += 1

    monkeypatch.setattr(main.QMessageBox, "critical", _fake_critical)

    with caplog.at_level(logging.CRITICAL):
        with pytest.raises(SystemExit) as excinfo:
            main._resolve_role()

    assert excinfo.value.code == 1
    assert dialogs["critical"] == 1
    assert any(
        "Client bootstrap requested a second late-wizard restart" in record.getMessage()
        for record in caplog.records
    )


def test_restart_app_subprocess_resets_pyinstaller_environment(monkeypatch):
    """Manual restart path must also force a fresh onefile instance.

    F-001 (2026-04-22): after the fix, ``restart_app`` tries QProcess.startDetached
    first and falls back to subprocess.Popen only if that returns False / raises.
    Force the fallback explicitly so the test stays deterministic across OS
    versions (CreateProcessW behavior for a bogus path varies slightly).
    """
    import main
    importlib.reload(main)

    monkeypatch.setattr(main, "_quit_app", lambda: True)
    monkeypatch.setattr(main, "_release_single_instance_lock", lambda: None)
    monkeypatch.setattr(main.os.path, "exists", lambda _p: False)
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setattr(main.sys, "executable", r"C:\fake\TrademarkMonitor.exe", raising=False)

    # Force the Popen fallback by making QProcess.startDetached report failure.
    class _FailingQProcess:
        def setProgram(self, _p): pass
        def setArguments(self, _a): pass
        def setProcessEnvironment(self, _e): pass
        def startDetached(self):
            return False, -1

    import PyQt6.QtCore as QtCore
    monkeypatch.setattr(QtCore, "QProcess", _FailingQProcess)

    captured: dict[str, object] = {}

    class _FakeProc:
        pid = 31337

        def wait(self, timeout):
            raise subprocess.TimeoutExpired(cmd=["TrademarkMonitor.exe"], timeout=timeout)

    def _fake_popen(argv, **kwargs):
        captured["argv"] = list(argv)
        captured["env"] = kwargs.get("env")
        return _FakeProc()

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)
    monkeypatch.setattr(
        main.os,
        "_exit",
        lambda code: (_ for _ in ()).throw(SystemExit(code)),
    )

    with pytest.raises(SystemExit) as excinfo:
        main.restart_app()

    assert excinfo.value.code == 0
    assert captured["argv"] == [r"C:\fake\TrademarkMonitor.exe"]
    assert captured["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


def test_restart_app_popen_raise_does_not_exit_and_shows_dialog(monkeypatch):
    """F-001 regression: a Popen that raises must NOT terminate the current
    process. Pre-fix flow called ``_quit_app()`` → ``Popen`` → ``os._exit(0)``
    unconditionally; a Popen raise left the user with a dead app and no
    replacement. Post-fix flow must:
      * NOT call os._exit,
      * NOT call _quit_app (parent state must stay intact),
      * surface a visible ``QMessageBox.critical`` so the user knows to
        relaunch manually.
    """
    import main
    importlib.reload(main)

    # Spy state.
    called: dict[str, int] = {
        "quit_app": 0,
        "os_exit": 0,
        "critical_dialog": 0,
        "popen": 0,
    }

    # _quit_app MUST NOT be reached on spawn failure (F-001 invariant).
    def _fake_quit_app():
        called["quit_app"] += 1
        return True

    monkeypatch.setattr(main, "_quit_app", _fake_quit_app)
    monkeypatch.setattr(main, "_release_single_instance_lock", lambda: None)
    monkeypatch.setattr(main.os.path, "exists", lambda _p: False)
    monkeypatch.setattr(main.sys, "frozen", False, raising=False)

    # Force both strategies to fail: QProcess returns (False, -1), Popen raises.
    class _FailingQProcess:
        def setProgram(self, _p): pass
        def setArguments(self, _a): pass
        def setProcessEnvironment(self, _e): pass
        def startDetached(self):
            return False, -1

    import PyQt6.QtCore as QtCore
    monkeypatch.setattr(QtCore, "QProcess", _FailingQProcess)

    def _raising_popen(*a, **k):
        called["popen"] += 1
        raise OSError("simulated spawn failure (permission denied)")

    monkeypatch.setattr(subprocess, "Popen", _raising_popen)

    # Capture os._exit — fixed behavior must NOT invoke it.
    def _fake_exit(code):
        called["os_exit"] += 1
        raise SystemExit(code)

    monkeypatch.setattr(main.os, "_exit", _fake_exit)

    # Capture the failure dialog — fixed behavior MUST surface it.
    def _fake_critical(*a, **k):
        called["critical_dialog"] += 1

    monkeypatch.setattr(main.QMessageBox, "critical", _fake_critical)

    # Avoid the import-active gate asking (it would try to open a real dialog).
    from utils import app_state
    monkeypatch.setattr(app_state, "is_import_active", lambda: False)

    # restart_app must return normally (no SystemExit, no os._exit).
    main.restart_app()

    assert called["popen"] == 1, "subprocess.Popen should be tried as fallback"
    assert called["os_exit"] == 0, (
        "F-001: os._exit must NOT be called when spawn fails — the current "
        "process must keep running so the user can relaunch manually"
    )
    assert called["quit_app"] == 0, (
        "F-001: _quit_app must NOT be called when spawn fails — the parent "
        "process state (DB, scheduler, tray, Qt event loop) must stay intact"
    )
    assert called["critical_dialog"] >= 1, (
        "F-001: the user must see a visible 'Restart Failed' dialog so the "
        "failure is not silent"
    )


def test_restart_app_child_immediate_death_does_not_exit(monkeypatch):
    """F-001 companion: if Popen returns a running child but the child exits
    in the first 100 ms (PyInstaller bootloader crash, missing DLL), the
    parent must not terminate itself — same guarantees as the Popen-raise
    case above.
    """
    import main
    importlib.reload(main)

    called: dict[str, int] = {
        "quit_app": 0,
        "os_exit": 0,
        "critical_dialog": 0,
    }

    monkeypatch.setattr(main, "_quit_app", lambda: called.__setitem__("quit_app", called["quit_app"] + 1) or True)
    monkeypatch.setattr(main, "_release_single_instance_lock", lambda: None)
    monkeypatch.setattr(main.os.path, "exists", lambda _p: False)
    monkeypatch.setattr(main.sys, "frozen", False, raising=False)

    class _FailingQProcess:
        def setProgram(self, _p): pass
        def setArguments(self, _a): pass
        def setProcessEnvironment(self, _e): pass
        def startDetached(self):
            return False, -1

    import PyQt6.QtCore as QtCore
    monkeypatch.setattr(QtCore, "QProcess", _FailingQProcess)

    class _DeadChild:
        pid = 42424

        def wait(self, timeout):  # noqa: ARG002 — signature-compat stub
            return 1  # non-zero exit code observed inside the 0.1s probe window

    def _fake_popen(*a, **k):
        return _DeadChild()

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)

    def _fake_exit(code):
        called["os_exit"] += 1
        raise SystemExit(code)

    monkeypatch.setattr(main.os, "_exit", _fake_exit)

    def _fake_critical(*a, **k):
        called["critical_dialog"] += 1

    monkeypatch.setattr(main.QMessageBox, "critical", _fake_critical)

    from utils import app_state
    monkeypatch.setattr(app_state, "is_import_active", lambda: False)

    main.restart_app()

    assert called["os_exit"] == 0, "child immediate-death must not trigger os._exit"
    assert called["quit_app"] == 0, (
        "child immediate-death must not tear down the parent via _quit_app"
    )
    assert called["critical_dialog"] >= 1, (
        "user must see the immediate-death diagnostic dialog"
    )


def test_restart_app_qprocess_success_skips_popen_fallback(monkeypatch):
    """QProcess.startDetached is the preferred strategy. If it returns
    (True, pid), we must NOT also try subprocess.Popen, and we must reach
    os._exit(0) so the parent releases the lock + port for the child.
    """
    import main
    importlib.reload(main)

    called: dict[str, int] = {"popen": 0, "os_exit": 0, "quit_app": 0}

    monkeypatch.setattr(main, "_quit_app", lambda: called.__setitem__("quit_app", called["quit_app"] + 1) or True)
    monkeypatch.setattr(main, "_release_single_instance_lock", lambda: None)
    monkeypatch.setattr(main.os.path, "exists", lambda _p: False)
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setattr(main.sys, "executable", r"C:\fake\TrademarkMonitor.exe", raising=False)

    class _SucceedingQProcess:
        def setProgram(self, _p): pass
        def setArguments(self, _a): pass
        def setProcessEnvironment(self, _e): pass
        def startDetached(self):
            return True, 12345

    import PyQt6.QtCore as QtCore
    monkeypatch.setattr(QtCore, "QProcess", _SucceedingQProcess)

    def _fake_popen(*a, **k):
        called["popen"] += 1
        raise AssertionError("subprocess.Popen must not be reached when QProcess succeeded")

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)

    def _fake_exit(code):
        called["os_exit"] += 1
        raise SystemExit(code)

    monkeypatch.setattr(main.os, "_exit", _fake_exit)
    monkeypatch.setattr(main.QMessageBox, "critical", lambda *a, **k: None)

    from utils import app_state
    monkeypatch.setattr(app_state, "is_import_active", lambda: False)

    with pytest.raises(SystemExit) as excinfo:
        main.restart_app()

    assert excinfo.value.code == 0
    assert called["popen"] == 0, (
        "QProcess success path must not fall through to subprocess.Popen"
    )
    assert called["quit_app"] == 1, (
        "successful spawn path MUST call _quit_app before os._exit"
    )
    assert called["os_exit"] == 1
