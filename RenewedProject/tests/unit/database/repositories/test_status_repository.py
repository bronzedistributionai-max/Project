"""Tests for ``database.repositories.status_repository``."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from database.errors import UniqueViolationError

if TYPE_CHECKING:
    from database.repositories import StatusRepository


class TestStatusRepository:
    def test_add_returns_id(self, status_repo: StatusRepository) -> None:
        sid = status_repo.add(scope='w1', name='Active', color='#00FF00', sort_order=1)
        assert sid > 0

    def test_get_returns_dto(self, status_repo: StatusRepository) -> None:
        sid = status_repo.add(scope='w1', name='Pending', color=None, sort_order=2)
        dto = status_repo.get(sid)
        assert dto is not None
        assert dto.id == sid
        assert dto.scope == 'w1'
        assert dto.name == 'Pending'

    def test_get_returns_none_on_missing(self, status_repo: StatusRepository) -> None:
        assert status_repo.get(99999) is None

    def test_find_all_filters_by_scope(self, status_repo: StatusRepository) -> None:
        status_repo.add(scope='w1', name='X', color=None, sort_order=0)
        status_repo.add(scope='w1', name='Y', color=None, sort_order=1)
        status_repo.add(scope='w2', name='Z', color=None, sort_order=0)
        rows_w1 = status_repo.find_all(scope='w1')
        assert len(rows_w1) == 2
        rows_w2 = status_repo.find_all(scope='w2')
        assert len(rows_w2) == 1

    def test_find_all_default_excludes_deleted(self, status_repo: StatusRepository) -> None:
        sid = status_repo.add(scope='w1', name='Tmp', color=None, sort_order=0)
        status_repo.delete(sid)
        rows = status_repo.find_all(scope='w1')
        assert all(r.id != sid for r in rows)
        rows_with_deleted = status_repo.find_all(scope='w1', include_deleted=True)
        assert any(r.id == sid for r in rows_with_deleted)

    def test_update_partial_fields(self, status_repo: StatusRepository) -> None:
        sid = status_repo.add(scope='w1', name='Old', color=None, sort_order=0)
        ok = status_repo.update(sid, name='New', sort_order=5)
        assert ok is True
        dto = status_repo.get(sid)
        assert dto is not None
        assert dto.name == 'New'
        assert dto.sort_order == 5

    def test_delete_marks_tombstone(self, status_repo: StatusRepository) -> None:
        sid = status_repo.add(scope='w1', name='Z', color=None, sort_order=0)
        ok = status_repo.delete(sid)
        assert ok is True
        dto = status_repo.get(sid)
        assert dto is not None
        assert dto.deleted_at is not None

    def test_unique_per_scope_active(self, status_repo: StatusRepository) -> None:
        status_repo.add(scope='w1', name='Active', color=None, sort_order=0)
        with pytest.raises(UniqueViolationError):
            status_repo.add(scope='w1', name='Active', color=None, sort_order=0)
