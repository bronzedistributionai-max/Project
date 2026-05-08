"""Tests for ``database.repositories.history_repository``."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from database.contracts.audit_payload import AuditPayload
from database.schema.enums import ChangeType

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from configuration.identity import AuditContext
    from database.repositories import (
        CaseRepository,
        HistoryRepository,
    )


class TestHistoryRepository:
    def test_append_returns_id(
        self,
        engine: Engine,
        history_repo: HistoryRepository,
        audit_ctx: AuditContext,
    ) -> None:
        # ``case_id=None`` so we don't need a real cases row (PG enforces
        # the FK strictly when set). Audit row stands independently per
        # Blueprint §9.5.
        payload = AuditPayload(
            audit_ctx=audit_ctx,
            change_type=ChangeType.INSERT,
            case_id=None,
            case_id_snapshot=1,
        )
        # Per Audit Fix R-01: ``append`` requires the caller's connection.
        with engine.begin() as conn:
            rid = history_repo.append(payload, connection=conn)
        assert rid > 0

    def test_find_by_case_returns_audit_trail(
        self,
        case_repo: CaseRepository,
        history_repo: HistoryRepository,
        audit_ctx: AuditContext,
        status_id: int,
    ) -> None:
        cid = case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        case_repo.update(
            cid, expected_version=1, fields={'status_id': status_id}, audit_ctx=audit_ctx
        )
        case_repo.delete_soft(cid, expected_version=2, audit_ctx=audit_ctx)
        rows = history_repo.find_by_case(case_id=cid)
        assert len(rows) == 3
        # All three change types present (PG ``changed_at DEFAULT now()``
        # may collapse to identical microsecond timestamps when three
        # writes happen back-to-back inside one test, so we assert on the
        # set of change types rather than relying on order).
        types = {r.change_type for r in rows}
        assert types == {'INSERT', 'UPDATE', 'SOFT_DELETE'}

    def test_case_id_snapshot_survives_hard_delete(
        self,
        case_repo: CaseRepository,
        history_repo: HistoryRepository,
        audit_ctx: AuditContext,
        status_id: int,
        engine: Engine,
    ) -> None:
        cid = case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        case_repo.delete_soft(cid, expected_version=1, audit_ctx=audit_ctx)
        # Hard delete via purge.
        case_repo.purge_tombstones(retention_days=0)
        # Audit trail still findable by case_id_snapshot.
        rows = history_repo.find_by_case(case_id=cid)
        assert len(rows) >= 2  # INSERT + SOFT_DELETE
        assert all(r.case_id_snapshot == cid for r in rows)

    def test_find_by_scope(
        self,
        case_repo: CaseRepository,
        history_repo: HistoryRepository,
        audit_ctx: AuditContext,
        status_id: int,
    ) -> None:
        case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        rows = history_repo.find_by_scope(scope='workspace1')
        assert len(rows) >= 1

    def test_purge_old_negative_raises(
        self,
        history_repo: HistoryRepository,
    ) -> None:
        with pytest.raises(ValueError):
            history_repo.purge_old(retention_days=-1)
