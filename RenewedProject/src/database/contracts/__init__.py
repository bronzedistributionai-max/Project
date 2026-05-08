"""``contracts/`` — Repository Protocols + AuditPayload + read DTOs.

Per Blueprint §7 + §12 + Phase 4 D-06 (Protocols, NOT abstract base classes).
"""

from __future__ import annotations

from database.contracts.audit_payload import AuditPayload
from database.contracts.case_repository import CaseRepositoryProtocol
from database.contracts.column_meta_repository import ColumnMetaRepositoryProtocol
from database.contracts.dtos import (
    AuditRowDTO,
    CaseDTO,
    ColumnMetaDTO,
    SettingDTO,
    StatusDTO,
)
from database.contracts.history_repository import HistoryRepositoryProtocol
from database.contracts.search_repository import SearchRepositoryProtocol
from database.contracts.settings_storage_repository import (
    SettingsStorageRepositoryProtocol,
)
from database.contracts.status_repository import StatusRepositoryProtocol

__all__ = [
    # ---- Protocols ----
    'CaseRepositoryProtocol',
    'ColumnMetaRepositoryProtocol',
    'HistoryRepositoryProtocol',
    'SearchRepositoryProtocol',
    'SettingsStorageRepositoryProtocol',
    'StatusRepositoryProtocol',
    # ---- DTOs + payload ----
    'AuditPayload',
    'AuditRowDTO',
    'CaseDTO',
    'ColumnMetaDTO',
    'SettingDTO',
    'StatusDTO',
]
