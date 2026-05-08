"""SQL ENUM-style closed lists used in CHECK constraints.

Per Blueprint §10.4 + §12.1-§12.4 — values stored as text + CHECK enforced.

Storage strategy: values are stored as ``TEXT`` with CHECK constraints
rather than native PostgreSQL ``ENUM`` types because:
1. Avoids ``ALTER TYPE`` migrations when adding values (CHECK constraint
   update is simpler + reversible per Alembic revision).
2. Matches Architecture §10 (DB structural constraints discipline).

PostgreSQL is the only source of truth for this layer (per user directive
2026-05-08). Earlier mentions of SQLite portability have been removed.
"""

from __future__ import annotations

import enum


class ChangeType(enum.Enum):
    """``history_log.change_type`` enum (Blueprint §12.4)."""

    INSERT = 'INSERT'
    UPDATE = 'UPDATE'
    SOFT_DELETE = 'SOFT_DELETE'
    RESTORE = 'RESTORE'
    HARD_DELETE = 'HARD_DELETE'
    BATCH_UPDATE = 'BATCH_UPDATE'
    NOTIFY = 'NOTIFY'


class DataType(enum.Enum):
    """``column_meta.data_type`` enum (Blueprint §10.2 + §12.3)."""

    TEXT = 'text'
    NUMBER = 'number'
    DATE = 'date'
    BOOLEAN = 'boolean'


class IndexStrategy(enum.Enum):
    """``column_meta.index_strategy`` enum (Blueprint §10.2 + §10.6)."""

    NONE = 'none'
    GIN_JSONB = 'gin_jsonb'
    GENERATED_BTREE = 'generated_btree'
    GENERATED_TRIGRAM = 'generated_trigram'


class ActorKind(enum.Enum):
    """``history_log.actor_kind`` enum.

    Values mirror Phase 2 ``configuration.identity.ActorKind`` (lowercase
    StrEnum). Storing the same strings keeps audit rows round-trippable to
    ``IdentityContext`` representations.
    """

    USER = 'user'
    SYSTEM = 'system'
    SCHEDULER = 'scheduler'
    RPC_CALLER = 'rpc_caller'
    API_TOKEN = 'api_token'
    MAINTENANCE = 'maintenance'


def enum_values(cls: type[enum.Enum]) -> tuple[str, ...]:
    """Return the closed-list values of an enum class as a sorted tuple."""
    return tuple(sorted(member.value for member in cls))


__all__ = [
    'ActorKind',
    'ChangeType',
    'DataType',
    'IndexStrategy',
    'enum_values',
]
