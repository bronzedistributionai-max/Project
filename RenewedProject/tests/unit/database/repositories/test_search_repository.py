"""Tests for ``database.repositories.search_repository`` (PostgreSQL pg_trgm)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from configuration.identity import AuditContext
    from database.repositories import CaseRepository, SearchRepository


class TestSearchRepositoryPostgres:
    """pg_trgm + GIN partial index over ``cases.user_fields::text``."""

    def test_substring_match(
        self,
        case_repo: CaseRepository,
        search_repo: SearchRepository,
        audit_ctx: AuditContext,
        status_id: int,
    ) -> None:
        case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={'trademark_name': 'Acme Brand Co'},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={'trademark_name': 'Other Brand'},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        rows = search_repo.search('acme', scope='workspace1')
        assert len(rows) == 1

    def test_tombstone_excluded(
        self,
        case_repo: CaseRepository,
        search_repo: SearchRepository,
        audit_ctx: AuditContext,
        status_id: int,
    ) -> None:
        cid = case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={'trademark_name': 'GhostMark'},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        case_repo.delete_soft(cid, expected_version=1, audit_ctx=audit_ctx)
        rows = search_repo.search('ghostmark', scope='workspace1')
        assert rows == []

    def test_per_scope_isolation(
        self,
        case_repo: CaseRepository,
        search_repo: SearchRepository,
        audit_ctx: AuditContext,
        status_id: int,
    ) -> None:
        case_repo.insert(
            scope='workspace1',
            status_id=status_id,
            user_fields={'trademark_name': 'OnlyW1'},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        rows = search_repo.search('onlyw1', scope='workspace2')
        assert rows == []

    def test_empty_query_returns_empty(
        self,
        search_repo: SearchRepository,
    ) -> None:
        assert search_repo.search('', scope='workspace1') == []
        assert search_repo.search('   ', scope='workspace1') == []
