"""``status_meta`` table — status type definitions per scope.

Per Blueprint §12.2 + Architecture §7.2.

Constraints:
- ``id BIGSERIAL PRIMARY KEY``.
- ``scope NOT NULL`` — workspace identifier.
- ``name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 100)``.
- UNIQUE ``(scope, lower(name)) WHERE deleted_at IS NULL`` — case-insensitive
  per-scope uniqueness, allows re-add after soft-delete.
- ``color TEXT`` — hex color reference (validated by BL).
- ``sort_order INT NOT NULL DEFAULT 0``.
- ``deleted_at TIMESTAMPTZ NULL`` — soft delete.
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Table,
    text,
)

from database.schema.metadata import metadata

status_meta_table = Table(
    'status_meta',
    metadata,
    Column('id', BigInteger, primary_key=True, autoincrement=True),
    Column('scope', String(64), nullable=False),
    Column('name', String(100), nullable=False),
    Column('color', String(16), nullable=True),
    Column('sort_order', Integer, nullable=False, server_default=text('0')),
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
    CheckConstraint('length(name) BETWEEN 1 AND 100', name='name_length'),
    Index('ix_status_meta_scope_id', 'scope', 'id'),
    # Per Blueprint §12.2: case-insensitive partial unique index gated to
    # alive rows so soft-deleted statuses don't block re-adding the same name.
    Index(
        'uq_status_meta_scope_name_alive',
        'scope',
        text('lower(name)'),
        unique=True,
        postgresql_where=text('deleted_at IS NULL'),
    ),
)


__all__ = ['status_meta_table']
