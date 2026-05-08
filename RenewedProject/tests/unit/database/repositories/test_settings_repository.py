"""Tests for ``database.repositories.settings_storage_repository``."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from configuration.identity import AuditContext
    from database.repositories import SettingsStorageRepository


class TestSettingsStorageRepository:
    def test_set_and_get(
        self,
        settings_repo: SettingsStorageRepository,
        audit_ctx: AuditContext,
    ) -> None:
        gen = settings_repo.set('a.b', '42', audit_ctx=audit_ctx)
        assert gen >= 1
        dto = settings_repo.get('a.b')
        assert dto is not None
        assert dto.value == '42'
        assert dto.generation == gen

    def test_get_missing_returns_none(
        self,
        settings_repo: SettingsStorageRepository,
    ) -> None:
        assert settings_repo.get('does.not.exist') is None

    def test_set_increments_generation(
        self,
        settings_repo: SettingsStorageRepository,
        audit_ctx: AuditContext,
    ) -> None:
        gen1 = settings_repo.set('k', 'v1', audit_ctx=audit_ctx)
        gen2 = settings_repo.set('k', 'v2', audit_ctx=audit_ctx)
        assert gen2 > gen1
        dto = settings_repo.get('k')
        assert dto is not None
        assert dto.value == 'v2'
        assert dto.generation == gen2

    def test_get_global_generation(
        self,
        settings_repo: SettingsStorageRepository,
        audit_ctx: AuditContext,
    ) -> None:
        settings_repo.set('a', '1', audit_ctx=audit_ctx)
        settings_repo.set('b', '2', audit_ctx=audit_ctx)
        gen = settings_repo.get_generation()
        assert gen >= 2

    def test_list_all(
        self,
        settings_repo: SettingsStorageRepository,
        audit_ctx: AuditContext,
    ) -> None:
        settings_repo.set('a', '1', audit_ctx=audit_ctx)
        settings_repo.set('b', '2', audit_ctx=audit_ctx)
        rows = settings_repo.list_all()
        keys = {r.key for r in rows}
        assert keys == {'a', 'b'}
