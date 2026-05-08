"""Read-DTOs returned by Repository contracts.

Per Phase 4 D-16: Pydantic v2 frozen models for read DTOs (consumer-facing).
Internal SQL writes use SQLAlchemy Core directly without intermediate ORM.

These DTOs:
- Are immutable (Pydantic ``frozen=True``).
- Carry tombstone visibility (``deleted_at`` field — None means alive).
- Carry OCC version (``version`` field).
- Are constructed from raw SQLAlchemy ``Row`` objects by Repository code.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _ImmutableModel(BaseModel):
    model_config = ConfigDict(frozen=True, strict=False)


class StatusDTO(_ImmutableModel):
    """Read-DTO for ``status_meta`` rows."""

    id: int
    scope: str
    name: str
    color: str | None = None
    sort_order: int = 0
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None


class CaseDTO(_ImmutableModel):
    """Read-DTO for ``cases`` rows."""

    id: int
    scope: str
    status_id: int | None = None
    user_fields: dict[str, Any] = Field(default_factory=dict)
    version: int
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    notified_today: int = 0
    last_notification_date: datetime | None = None
    deadline: datetime | None = None


class ColumnMetaDTO(_ImmutableModel):
    """Read-DTO for ``column_meta`` rows."""

    id: int
    scope: str
    field_name: str
    data_type: str
    is_essential: bool = False
    essential_role: str | None = None
    display_name: str | None = None
    validation_rules: dict[str, Any] | None = None
    generation: int = 1
    index_strategy: str = 'none'
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None


class AuditRowDTO(_ImmutableModel):
    """Read-DTO for ``history_log`` rows."""

    id: int
    case_id: int | None
    case_id_snapshot: int
    changed_by: str
    actor_kind: str
    ip_address: str | None = None
    scope: str
    correlation_id: str | None = None
    request_id: str | None = None
    change_type: str
    field_name: str | None = None
    old_value: str | None = None
    new_value: str | None = None
    payload: dict[str, Any] | None = None
    changed_at: datetime


class SettingDTO(_ImmutableModel):
    """Read-DTO for ``app_settings`` rows."""

    key: str
    value: str | None
    generation: int
    updated_at: datetime


__all__ = [
    'AuditRowDTO',
    'CaseDTO',
    'ColumnMetaDTO',
    'SettingDTO',
    'StatusDTO',
]
