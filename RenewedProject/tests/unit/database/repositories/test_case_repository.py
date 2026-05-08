"""Tests for ``database.repositories.case_repository`` — OCC + tombstones + audit."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from database.errors import (
    MissingAuditContextError,
    OptimisticLockError,
    TombstoneRestoreOutsideWindowError,
)

if TYPE_CHECKING:
    from configuration.identity import AuditContext
    from database.repositories import CaseRepository, HistoryRepository


class TestInsert:
    def test_insert_returns_id_and_audit_row(
        self,
        case_repo: CaseRepository,
        history_repo: HistoryRepository,
        audit_ctx: AuditContext,
        status_id: int,
    ) -> None:
        cid = case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={'app_no': 'A1'},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        assert cid > 0
        # Audit row written atomically.
        rows = history_repo.find_by_case(case_id=cid)
        assert len(rows) == 1
        assert rows[0].change_type == 'INSERT'
        assert rows[0].case_id_snapshot == cid

    def test_insert_without_audit_ctx_raises(
        self,
        case_repo: CaseRepository,
        status_id: int,
    ) -> None:
        with pytest.raises(MissingAuditContextError):
            case_repo.insert(
                scope='workspace1',
                status_id=status_id,
                user_fields={},
                deadline=None,
                audit_ctx=None,  # type: ignore[arg-type]
            )


class TestOCCUpdate:
    def test_update_succeeds_with_correct_version(
        self,
        case_repo: CaseRepository,
        audit_ctx: AuditContext,
        status_id: int,
    ) -> None:
        cid = case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={'k': 'v'},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        new_v = case_repo.update(
            cid, expected_version=1, fields={'status_id': status_id}, audit_ctx=audit_ctx
        )
        assert new_v == 2

    def test_update_with_stale_version_raises(
        self,
        case_repo: CaseRepository,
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
        with pytest.raises(OptimisticLockError):
            case_repo.update(
                cid, expected_version=1, fields={'status_id': status_id}, audit_ctx=audit_ctx
            )

    def test_update_unknown_field_raises_value_error(
        self,
        case_repo: CaseRepository,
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
        with pytest.raises(ValueError):
            case_repo.update(
                cid,
                expected_version=1,
                fields={'unknown_column': 'x'},
                audit_ctx=audit_ctx,
            )


class TestSoftDeleteAndRestore:
    def test_soft_delete_makes_row_invisible(
        self,
        case_repo: CaseRepository,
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
        case_repo.delete_soft(cid, expected_version=1, audit_ctx=audit_ctx)
        assert case_repo.get(cid, scope='workspace1') is None

    def test_restore_brings_back(
        self,
        case_repo: CaseRepository,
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
        case_repo.delete_soft(cid, expected_version=1, audit_ctx=audit_ctx)
        case_repo.restore(cid, audit_ctx=audit_ctx)
        rec = case_repo.get(cid, scope='workspace1')
        assert rec is not None
        assert rec.deleted_at is None

    def test_restore_on_alive_row_raises(
        self,
        case_repo: CaseRepository,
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
        with pytest.raises(TombstoneRestoreOutsideWindowError):
            case_repo.restore(cid, audit_ctx=audit_ctx)


class TestFindAndScopeIsolation:
    def test_find_excludes_tombstones_by_default(
        self,
        case_repo: CaseRepository,
        audit_ctx: AuditContext,
        status_id: int,
    ) -> None:
        cid_a = case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        cid_b = case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        case_repo.delete_soft(cid_a, expected_version=1, audit_ctx=audit_ctx)
        rows = case_repo.find(scope='workspace1')
        ids = {r.id for r in rows}
        assert cid_b in ids
        assert cid_a not in ids

    def test_find_include_deleted_returns_tombstones(
        self,
        case_repo: CaseRepository,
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
        case_repo.delete_soft(cid, expected_version=1, audit_ctx=audit_ctx)
        rows = case_repo.find(scope='workspace1', include_deleted=True)
        assert any(r.id == cid for r in rows)

    def test_scope_isolation(
        self,
        case_repo: CaseRepository,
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
        # Different scope: invisible.
        rec = case_repo.get(cid, scope='workspace2')
        assert rec is None
        rows = case_repo.find(scope='workspace2')
        assert all(r.id != cid for r in rows)


class TestMarkNotifiedBatch:
    def test_marks_all_alive_rows(
        self,
        case_repo: CaseRepository,
        audit_ctx: AuditContext,
        status_id: int,
    ) -> None:
        ids = tuple(
            case_repo.insert(
                scope='workspace1',
                status_id=status_id,
                user_fields={},
                deadline=None,
                audit_ctx=audit_ctx,
            )
            for _ in range(3)
        )
        rowcount = case_repo.mark_notified_batch(ids, scope='workspace1', audit_ctx=audit_ctx)
        assert rowcount == 3
        # Verify notified_today flag set.
        for cid in ids:
            rec = case_repo.get(cid, scope='workspace1')
            assert rec is not None
            assert rec.notified_today == 1

    def test_skips_tombstones(
        self,
        case_repo: CaseRepository,
        audit_ctx: AuditContext,
        status_id: int,
    ) -> None:
        cid_alive = case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        cid_dead = case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        case_repo.delete_soft(cid_dead, expected_version=1, audit_ctx=audit_ctx)
        rowcount = case_repo.mark_notified_batch(
            (cid_alive, cid_dead), scope='workspace1', audit_ctx=audit_ctx
        )
        assert rowcount == 1


class TestPurgeTombstones:
    def test_purge_negative_retention_raises(
        self,
        case_repo: CaseRepository,
    ) -> None:
        with pytest.raises(ValueError):
            case_repo.purge_tombstones(-1)

    def test_purge_zero_retention_clears_all_tombstones(
        self,
        case_repo: CaseRepository,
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
        case_repo.delete_soft(cid, expected_version=1, audit_ctx=audit_ctx)
        rowcount = case_repo.purge_tombstones(0)
        assert rowcount == 1
