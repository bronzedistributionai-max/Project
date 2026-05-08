"""``BackupPort`` Protocol projection (Phase 6 Step 2).

Per Services & Jobs Implementation Blueprint §28 Step 2 + Architecture §13
(MaintenanceService — DR drill = TW-01 + Manifest §4.14).

``MaintenanceService`` calls ``BackupPort.create_backup(...)`` /
``restore_backup(...)`` to perform DR drills + scheduled backups. The
concrete adapter (probably ``shared_primitives.backup.PgBackupAdapter``
or similar) lives outside ``src/services/`` and is wired in Phase 9.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from datetime import datetime
from typing import Protocol, runtime_checkable


@_dc(frozen=True, slots=True)
class BackupResult:
    """Result of a backup operation (frozen).

    Attributes:
        backup_id: Stable identifier for the backup artifact (e.g. file name).
        size_bytes: Size of the backup in bytes.
        completed_at: Completion timestamp.
        location: Primary storage location (e.g. file system path).
        secondary_location: Optional secondary location (off-site copy).
    """

    backup_id: str
    size_bytes: int
    completed_at: datetime
    location: str
    secondary_location: str | None = None


@runtime_checkable
class BackupPort(Protocol):
    """Domain-level backup surface.

    Per Services & Jobs Architecture §13 + Manifest §4.14 (DR drill).

    Implementations:

    - Create + restore PostgreSQL logical / physical backups.
    - Verify checksums on restore (DR drill — Phase 9 / Lifecycle).
    - Prune old backups per ``BackupConfig.retention_count``.
    """

    def create_backup(self, *, scope: str | None) -> BackupResult:
        """Create a new backup; returns a ``BackupResult``."""
        ...

    def restore_backup(self, *, backup_id: str, dry_run: bool) -> bool:
        """Restore a backup (or dry-run verify it for DR drill)."""
        ...

    def list_backups(self, *, scope: str | None) -> list[BackupResult]:
        """All available backups in scope."""
        ...

    def prune(self, *, retention_count: int) -> int:
        """Prune backups exceeding retention; returns pruned count."""
        ...


__all__ = ['BackupPort', 'BackupResult']
