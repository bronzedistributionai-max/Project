"""Tests for ``logging_diagnostics.correlation``."""

from __future__ import annotations

import re

from logging_diagnostics.correlation import (
    DIAGNOSTIC_ID_PREFIX,
    CorrelationSnapshot,
    DiagnosticIdGenerator,
    capture_snapshot,
    generate_diagnostic_id,
)
from shared_primitives.correlation import CorrelationContext


class TestDiagnosticId:
    def test_format(self) -> None:
        diag_id = generate_diagnostic_id()
        assert diag_id.startswith(DIAGNOSTIC_ID_PREFIX)
        # 32-char UUID4 hex after prefix.
        suffix = diag_id[len(DIAGNOSTIC_ID_PREFIX) :]
        assert re.match(r'^[a-f0-9]{32}$', suffix)

    def test_uniqueness(self) -> None:
        ids = {generate_diagnostic_id() for _ in range(1000)}
        assert len(ids) == 1000

    def test_static_method_form(self) -> None:
        assert DiagnosticIdGenerator.next().startswith(DIAGNOSTIC_ID_PREFIX)


class TestCorrelationSnapshot:
    def test_empty(self) -> None:
        s = CorrelationSnapshot.empty()
        assert s.correlation_id is None
        assert s.request_id is None

    def test_capture_from_context(self) -> None:
        ctx = CorrelationContext(
            correlation_id='abc123',
            request_id='req456',
            job_id=None,
            user_hash='hashed',
            scope='tenantX',
        )
        s = capture_snapshot(ctx)
        assert s.correlation_id == 'abc123'
        assert s.request_id == 'req456'
        assert s.scope == 'tenantX'

    def test_capture_none(self) -> None:
        s = capture_snapshot(None)
        assert s.correlation_id is None
