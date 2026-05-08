"""Tests for ``database.audit`` — BUG-06 latch + with_audit boundary."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from database.audit import (
    AuditEventPublisher,
    AuditFailureLatch,
    AuditPayloadBuilder,
    with_audit,
)
from database.contracts.audit_payload import AuditPayload
from database.engine.transaction_context import TransactionContext
from database.errors import AuditWriteError, MissingAuditContextError
from database.schema.enums import ChangeType
from shared_primitives.events import EventNames

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from configuration.identity import AuditContext
    from database.repositories import HistoryRepository


class _StubPub:
    """Phase 1 ``EventPublisher``-compatible stub."""

    def __init__(self) -> None:
        self.events: list[tuple[str, object]] = []

    def publish(
        self,
        event_name: str,
        payload: object,
        correlation_context: object | None = None,
        causation_id: str | None = None,
    ) -> None:
        del correlation_context, causation_id
        self.events.append((event_name, payload))

    def publish_after_commit(
        self,
        event_name: str,
        payload: object,
        commit_hook: object,
        correlation_context: object | None = None,
        causation_id: str | None = None,
    ) -> None:
        del event_name, payload, commit_hook, correlation_context, causation_id

    def close(self) -> None:
        pass


class TestAuditPayloadBuilder:
    def test_validates_audit_ctx(self) -> None:
        builder = AuditPayloadBuilder()
        with pytest.raises(MissingAuditContextError):
            builder.for_insert(case_id=1, audit_ctx=None)


class TestAuditFailureLatch:
    def test_record_success_publishes_succeeded_event(self) -> None:
        pub = _StubPub()
        latch = AuditFailureLatch(AuditEventPublisher(pub), threshold=3)
        latch.record_success()
        assert any(e[0] == EventNames.AUDIT_WRITE_SUCCEEDED for e in pub.events)

    def test_record_failure_publishes_per_failure(self) -> None:
        pub = _StubPub()
        latch = AuditFailureLatch(AuditEventPublisher(pub), threshold=3)
        latch.record_failure(reason='disk_full')
        assert any(e[0] == EventNames.AUDIT_WRITE_FAILED for e in pub.events)
        # Threshold not yet reached → no audit_log.failure event.
        assert not any(e[0] == EventNames.AUDIT_LOG_FAILURE for e in pub.events)

    def test_record_failure_trips_at_threshold(self) -> None:
        pub = _StubPub()
        latch = AuditFailureLatch(AuditEventPublisher(pub), threshold=3)
        for i in range(3):
            tripped = latch.record_failure(reason=f'fail-{i}')
            if i < 2:
                assert tripped is False
            else:
                assert tripped is True
        # Threshold tripped → audit_log.failure published once.
        assert sum(1 for e in pub.events if e[0] == EventNames.AUDIT_LOG_FAILURE) == 1

    def test_success_resets_counter(self) -> None:
        pub = _StubPub()
        latch = AuditFailureLatch(AuditEventPublisher(pub), threshold=3)
        latch.record_failure()
        latch.record_failure()
        latch.record_success()
        # Two more failures should NOT trip.
        latch.record_failure()
        latch.record_failure()
        assert sum(1 for e in pub.events if e[0] == EventNames.AUDIT_LOG_FAILURE) == 0

    def test_threshold_must_be_positive(self) -> None:
        pub = _StubPub()
        with pytest.raises(ValueError):
            AuditFailureLatch(AuditEventPublisher(pub), threshold=0)


class TestWithAudit:
    def test_with_audit_runs_operation_and_appends_audit(
        self,
        engine: Engine,
        history_repo: HistoryRepository,
        audit_latch: AuditFailureLatch,
        audit_ctx: AuditContext,
    ) -> None:
        operation_results: list[str] = []

        def op() -> str:
            operation_results.append('ran')
            return 'ok'

        # ``case_id=None`` lets the audit row stand independently of any real
        # cases row (PostgreSQL enforces the FK strictly when case_id is set).
        # This pattern matches Blueprint §9.5 — case_id may be NULL after a
        # hard delete (ON DELETE SET NULL); ``case_id_snapshot`` carries the
        # original value forever.
        payload = AuditPayload(
            audit_ctx=audit_ctx,
            change_type=ChangeType.INSERT,
            case_id=None,
            case_id_snapshot=1,
        )

        with TransactionContext(engine) as tx:
            result = with_audit(
                tx,
                operation=op,
                audit_payload=payload,
                history_repo=history_repo,
                failure_latch=audit_latch,
            )
        assert result == 'ok'
        assert operation_results == ['ran']

    def test_with_audit_propagates_audit_failure_as_typed(
        self,
        engine: Engine,
        audit_latch: AuditFailureLatch,
        audit_ctx: AuditContext,
    ) -> None:
        from typing import cast

        from sqlalchemy.engine import Connection

        from database.contracts.dtos import AuditRowDTO
        from database.contracts.history_repository import HistoryRepositoryProtocol

        # Stub history repo that always raises (matches Protocol shape exactly
        # — ``append`` now takes a keyword-only ``connection`` per Audit Fix
        # R-01).
        class _BadHistory:
            def append(self, payload: AuditPayload, *, connection: Connection) -> int:
                del payload, connection
                raise RuntimeError('disk full')

            def find_by_case(
                self, *, case_id: int, limit: int = 100, offset: int = 0
            ) -> list[AuditRowDTO]:
                del case_id, limit, offset
                return []

            def find_by_scope(
                self, *, scope: str, limit: int = 100, offset: int = 0
            ) -> list[AuditRowDTO]:
                del scope, limit, offset
                return []

            def purge_old(self, *, retention_days: int, scope: str | None = None) -> int:
                del retention_days, scope
                return 0

        # ``case_id=None`` keeps the test FK-clean (Blueprint §9.5).
        payload = AuditPayload(
            audit_ctx=audit_ctx,
            change_type=ChangeType.INSERT,
            case_id=None,
            case_id_snapshot=1,
        )
        with pytest.raises(AuditWriteError), TransactionContext(engine) as tx:
            with_audit(
                tx,
                operation=lambda: 'ok',
                audit_payload=payload,
                history_repo=cast(HistoryRepositoryProtocol, _BadHistory()),
                failure_latch=audit_latch,
            )
