"""Tests for ``logging_diagnostics.bootstrap``."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from logging_diagnostics.bootstrap import (
    ExcepthookInstaller,
    InitState,
    InitStateValue,
    LoggingBootstrap,
)
from logging_diagnostics.errors import (
    LoggingAlreadyStartedError,
    LoggingNotStartedError,
    LoggingSetupError,
)
from logging_diagnostics.redaction import create_redactor


class TestInitState:
    def test_initial_value(self) -> None:
        s = InitState()
        assert s.value == InitStateValue.UNINITIALIZED
        assert s.init_error is None

    def test_transition_to_ready(self) -> None:
        s = InitState()
        s.begin_initializing()
        assert s.value == InitStateValue.INITIALIZING
        s.mark_ready()
        assert s.value == InitStateValue.READY  # type: ignore[comparison-overlap]
        assert s.is_ready() is True

    def test_double_begin_raises(self) -> None:
        s = InitState()
        s.begin_initializing()
        with pytest.raises(LoggingAlreadyStartedError):
            s.begin_initializing()

    def test_mark_ready_from_uninitialized_raises(self) -> None:
        s = InitState()
        with pytest.raises(LoggingSetupError):
            s.mark_ready()

    def test_mark_failed_captures_error(self) -> None:
        s = InitState()
        err = RuntimeError('test')
        s.mark_failed(err)
        assert s.value == InitStateValue.FAILED
        assert s.init_error is err


class TestExcepthookInstaller:
    def test_install_replaces_sys_excepthook(self) -> None:
        previous = sys.excepthook
        try:
            installer = ExcepthookInstaller(create_redactor())
            installer.install_module_stage()
            assert sys.excepthook is not previous
            assert installer.installed is True
            installer.uninstall()
            assert sys.excepthook is previous
        finally:
            sys.excepthook = previous

    def test_install_idempotent(self) -> None:
        previous = sys.excepthook
        try:
            installer = ExcepthookInstaller(create_redactor())
            installer.install_module_stage()
            installer.install_module_stage()  # no-op
            assert installer.installed is True
            installer.uninstall()
        finally:
            sys.excepthook = previous

    def test_upgrade_to_main_stage(self) -> None:
        previous = sys.excepthook
        try:
            calls: list[str] = []

            def forward(scrubbed: str, _t: type[BaseException], _v: BaseException) -> None:
                calls.append(scrubbed)

            installer = ExcepthookInstaller(create_redactor())
            installer.install_module_stage()
            installer.upgrade_to_main_stage(new_forward=forward)
            assert installer.stage == 'main'
            installer.uninstall()
        finally:
            sys.excepthook = previous

    def test_keyboard_interrupt_passes_through(self) -> None:
        previous = sys.excepthook
        try:
            installer = ExcepthookInstaller(create_redactor())
            installer.install_module_stage()
            try:
                raise KeyboardInterrupt()
            except KeyboardInterrupt as exc:
                # Manual invoke — should not raise.
                installer._hook(type(exc), exc, exc.__traceback__)
            installer.uninstall()
        finally:
            sys.excepthook = previous


class TestLoggingBootstrap:
    def test_start_transitions_to_ready(self, tmp_path: Path) -> None:
        previous = sys.excepthook
        try:
            log_path = tmp_path / 'log.jsonl'
            boot = LoggingBootstrap(log_path)
            boot.start()
            assert boot.state.is_ready()
            # All public properties accessible.
            assert boot.redactor is not None
            assert boot.sink_registry is not None
            assert boot.excepthook is not None
            boot.stop()
            assert boot.state.value == InitStateValue.STOPPED
        finally:
            sys.excepthook = previous

    def test_redactor_property_before_start_raises(self, tmp_path: Path) -> None:
        boot = LoggingBootstrap(tmp_path / 'log.jsonl')
        with pytest.raises(LoggingNotStartedError):
            _ = boot.redactor

    def test_fail_loud_invoked_on_setup_error(self, tmp_path: Path) -> None:
        previous = sys.excepthook
        try:
            calls: list[BaseException] = []

            def fatal(exc: BaseException) -> None:
                calls.append(exc)

            # Force failure: parent dir does not exist (will raise SinkWriteError).
            bad_path = tmp_path / 'missing' / 'log.jsonl'
            boot = LoggingBootstrap(bad_path, fatal_handler=fatal)
            boot.start()
            assert boot.state.value == InitStateValue.FAILED
            assert len(calls) == 1
            assert isinstance(calls[0], LoggingSetupError)
        finally:
            sys.excepthook = previous

    def test_double_start_raises(self, tmp_path: Path) -> None:
        previous = sys.excepthook
        try:
            boot = LoggingBootstrap(tmp_path / 'log.jsonl')
            boot.start()
            with pytest.raises(LoggingAlreadyStartedError):
                boot.start()
            boot.stop()
        finally:
            sys.excepthook = previous
