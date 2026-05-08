"""``column_meta`` table — dynamic field metadata definitions per scope.

Per Blueprint §10.2 + §12.3 + Architecture §7.4.

Columns (per Blueprint §10.2):
- ``id BIGSERIAL PRIMARY KEY``.
- ``scope TEXT NOT NULL`` — workspace.
- ``field_name TEXT NOT NULL`` — JSONB key in ``cases.user_fields``.
- ``data_type TEXT NOT NULL CHECK (data_type IN ('text', 'number', 'date', 'boolean'))``.
- ``is_essential BOOLEAN NOT NULL DEFAULT FALSE``.
- ``essential_role TEXT NULL`` (e.g. ``'trademark_name'`` / ``'app_no'``).
- ``display_name TEXT`` — UI consumes; storage adapter only.
- ``validation_rules JSONB`` — Configuration owns shape; this column references.
- ``generation BIGINT NOT NULL DEFAULT 1`` — F-017 generation guard counter.
- ``index_strategy TEXT NOT NULL DEFAULT 'none'`` — promotion state.
- ``created_at`` / ``updated_at`` / ``deleted_at``.

Constraints:
- UNIQUE ``(scope, field_name) WHERE deleted_at IS NULL`` — per-scope unique
  field names; allows re-add after soft-delete.
- CHECK on ``data_type`` enum values.
- CHECK on ``index_strategy`` enum values.

PostgreSQL is the only source of truth for this layer (per user directive
2026-05-08 + Audit fix B-03/B-04). ``validation_rules`` uses native
PostgreSQL ``JSONB`` type (Blueprint §10.2 line 843).
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    String,
    Table,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from database.schema.enums import DataType, IndexStrategy, enum_values
from database.schema.metadata import metadata

_data_type_check = 'data_type IN (' + ', '.join(f"'{v}'" for v in enum_values(DataType)) + ')'
_index_strategy_check = (
    'index_strategy IN (' + ', '.join(f"'{v}'" for v in enum_values(IndexStrategy)) + ')'
)


column_meta_table = Table(
    'column_meta',
    metadata,
    Column('id', BigInteger, primary_key=True, autoincrement=True),
    Column('scope', String(64), nullable=False),
    Column('field_name', String(128), nullable=False),
    Column('data_type', String(16), nullable=False),
    Column('is_essential', Boolean, nullable=False, server_default=text('FALSE')),
    Column('essential_role', String(64), nullable=True),
    Column('display_name', String(256), nullable=True),
    Column('validation_rules', JSONB, nullable=True),
    Column('generation', BigInteger, nullable=False, server_default=text('1')),
    Column('index_strategy', String(32), nullable=False, server_default=text("'none'")),
    Column(
        'created_at',
        DateTime(timezone=True),
        nullable=False,
        server_default=text('CURRENT_TIMESTAMP'),
    ),
    Column(
        'updated_at',
        DateTime(timezone=True),
        nullable=False,
        server_default=text('CURRENT_TIMESTAMP'),
    ),
    Column('deleted_at', DateTime(timezone=True), nullable=True),
    CheckConstraint(_data_type_check, name='data_type_enum'),
    CheckConstraint(_index_strategy_check, name='index_strategy_enum'),
    CheckConstraint('generation >= 1', name='generation_positive'),
    Index(
        'uq_column_meta_scope_field_alive',
        'scope',
        'field_name',
        unique=True,
        postgresql_where=text('deleted_at IS NULL'),
    ),
    Index('ix_column_meta_scope', 'scope'),
)


__all__ = ['column_meta_table']
