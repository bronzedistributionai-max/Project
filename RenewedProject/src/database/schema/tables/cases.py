"""``cases`` table — core business entity storage.

Per Blueprint §10.1 (conceptual shape) + §12.1 + Architecture §7.1.

Columns (per Blueprint §10.1 lines 821-831):
- ``id BIGSERIAL PRIMARY KEY``.
- ``scope TEXT NOT NULL`` — workspace identifier.
- ``status_id BIGINT REFERENCES status_meta(id)``.
- ``user_fields JSONB NOT NULL DEFAULT '{}'`` (Direction A — Blueprint §10.1).
- ``version BIGINT NOT NULL DEFAULT 1`` — OCC field, increments on every UPDATE.
- ``deleted_at TIMESTAMPTZ NULL`` — tombstone (soft delete).
- ``created_at TIMESTAMPTZ NOT NULL DEFAULT now()``.
- ``updated_at TIMESTAMPTZ NOT NULL DEFAULT now()``.
- ``notified_today INT NOT NULL DEFAULT 0`` (preservation per F-011).
- ``last_notification_date TIMESTAMPTZ NULL``.
- ``deadline TIMESTAMPTZ NULL`` — typed stable column (filterable by BL).

Constraints (per Blueprint §10.4 lines 858-867 + §12.1 line 1028):
- ``CHECK (jsonb_typeof(user_fields) = 'object')`` — JSONB structural CHECK
  declared inline as a table-level CheckConstraint per Blueprint §10.4.
- FK ``status_id -> status_meta(id)``.
- Composite indexes for tombstone-aware queries.

PostgreSQL is the only source of truth for this layer (per user directive
2026-05-08 + Audit fix B-03/B-04). The ``JSONB`` type is the
PostgreSQL-native binary JSON representation indexable with GIN.
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from database.schema.metadata import metadata

cases_table = Table(
    'cases',
    metadata,
    Column('id', BigInteger, primary_key=True, autoincrement=True),
    Column('scope', String(64), nullable=False),
    Column(
        'status_id',
        BigInteger,
        ForeignKey('status_meta.id', name='fk_cases_status_id'),
        nullable=True,
    ),
    Column(
        'user_fields',
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    ),
    Column('version', BigInteger, nullable=False, server_default=text('1')),
    Column('deleted_at', DateTime(timezone=True), nullable=True),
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
    Column('notified_today', Integer, nullable=False, server_default=text('0')),
    Column('last_notification_date', DateTime(timezone=True), nullable=True),
    Column('deadline', DateTime(timezone=True), nullable=True),
    # Blueprint §10.4 line 860 — JSONB structural CHECK as a plain table-level
    # CheckConstraint (PostgreSQL-native ``jsonb_typeof`` function).
    CheckConstraint("jsonb_typeof(user_fields) = 'object'", name='user_fields_is_object'),
    CheckConstraint('version >= 1', name='version_positive'),
    CheckConstraint('notified_today IN (0, 1)', name='notified_today_bool'),
    # Composite indexes for tombstone-aware queries (Blueprint §12.1 line 1029).
    Index('ix_cases_scope_deleted_status', 'scope', 'deleted_at', 'status_id'),
    Index('ix_cases_scope_deleted_deadline', 'scope', 'deleted_at', 'deadline'),
    Index('ix_cases_status_id', 'status_id'),
)


__all__ = ['cases_table']
