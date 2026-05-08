"""Tests for ``logging_diagnostics.external``."""

from __future__ import annotations

from logging_diagnostics.external import SentryAdapter, SentryState
from logging_diagnostics.redaction import create_redactor


class TestSentryAdapterStates:
    def test_no_dsn_transitions_to_ready(self) -> None:
        adapter = SentryAdapter(dsn=None, redactor=create_redactor())
        assert adapter.state == SentryState.UNINITIALIZED
        adapter.start()
        assert adapter.state == SentryState.READY  # type: ignore[comparison-overlap]
        assert adapter.is_active is False

    def test_empty_dsn_transitions_to_ready(self) -> None:
        adapter = SentryAdapter(dsn='', redactor=create_redactor())
        adapter.start()
        assert adapter.state == SentryState.READY

    def test_role_disabled_overrides_dsn(self) -> None:
        adapter = SentryAdapter(
            dsn='https://abc@example.com/1',
            redactor=create_redactor(),
            role_disabled=True,
        )
        adapter.start()
        assert adapter.state == SentryState.DISABLED_BY_ROLE
        assert adapter.is_active is False

    def test_invalid_dsn_raises(self) -> None:
        from logging_diagnostics.errors import SentryDsnInvalidError

        adapter = SentryAdapter(dsn='not-a-dsn', redactor=create_redactor())
        try:
            adapter.start()
        except SentryDsnInvalidError:
            assert adapter.state == SentryState.DSN_INVALID
        else:
            raise AssertionError('expected SentryDsnInvalidError')

    def test_stop_transitions_to_stopped(self) -> None:
        adapter = SentryAdapter(dsn=None, redactor=create_redactor())
        adapter.start()
        adapter.stop()
        assert adapter.state == SentryState.STOPPED

    def test_report_methods_no_op_when_inactive(self) -> None:
        adapter = SentryAdapter(dsn=None, redactor=create_redactor())
        # No exceptions when adapter not active.
        adapter.report_message('test')
        adapter.add_breadcrumb('cat', 'msg')
        try:
            raise ValueError('x')
        except ValueError as exc:
            adapter.report_exception(type(exc), exc, exc.__traceback__)
