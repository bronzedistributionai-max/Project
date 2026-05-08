"""``SettingsStorageRepositoryProtocol`` — app_settings storage contract.

Per Blueprint §7.4 + Architecture §12.1.6 + Manifest §4.5 split.

Configuration & Identity owns key namespace + DEFAULTS + meaning;
Database owns the storage adapter only.

Owns:
- ``set(key, value, audit_ctx)`` (storage adapter only; audit_ctx required per §6.5).
- ``get(key) -> raw_value | None`` (no defaults — Configuration owns DEFAULTS).
- ``get_generation() -> int`` (stale-read detection).

Settings cache invalidation registered through the surrounding
``TransactionContext.register_post_commit_hook(callback)`` (RCG-003 / F-012
canonical name).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from configuration.identity import AuditContext
from database.contracts.dtos import SettingDTO


@runtime_checkable
class SettingsStorageRepositoryProtocol(Protocol):
    """Storage contract for the ``app_settings`` table."""

    def set(self, key: str, value: str | None, *, audit_ctx: AuditContext) -> int:
        """Atomic write with generation increment. Returns new generation."""
        ...

    def get(self, key: str) -> SettingDTO | None:
        """Read committed state. Returns None if key never written."""
        ...

    def get_generation(self) -> int:
        """Global generation counter (max generation across all keys)."""
        ...

    def list_all(self) -> list[SettingDTO]:
        """All settings rows (for diagnostic snapshots)."""
        ...


__all__ = ['SettingsStorageRepositoryProtocol']
