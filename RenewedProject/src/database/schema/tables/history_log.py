"""``history_log`` table — audit row storage with case_id_snapshot survival.

Per Blueprint §12.4 + Architecture §7.5.

Columns (per Blueprint §12.4):
- ``id BIGSERIAL PRIMARY KEY``.
- ``case_id BIGINT NULL FK ON DELETE SET NULL`` — references cases(id) but
  survives hard delete via ``case_id_snapshot`` (per row 3 invariant).
- ``case_id_snapshot BIGINT NOT NULL`` — denormalized; never NULLed on cascade.
- ``changed_by TEXT NOT NULL`` — actor identifier (from AuditContext.actor).
- ``actor_kind TEXT NOT NULL`` — Phase 2 ActorKind enum value.
- ``ip_address INET NULL`` — Architecture §7.5 line 328 ("ip_address INET").
  Stored as PostgreSQL native ``INET`` for type-safe address validation.
- ``scope TEXT NOT NULL`` — workspace identifier.
- ``correlation_id TEXT NULL`` — propagated from CorrelationContext.
- ``request_id TEXT NULL`` — per-request boundary value.
- ``change_type TEXT NOT NULL CHECK (...)`` — closed-list enum.
- ``field_name TEXT NULL`` — for UPDATE rows; NULL for INSERT/DELETE rows.
- ``old_value TEXT NULL`` / ``new_value TEXT NULL`` — pre/post values (TEXT).
- ``payload JSONB`` — structured payload for batch / multi-field changes.
- ``changed_at TIMESTAMPTZ NOT NULL DEFAULT now()``.

Partitioning (per Blueprint §12.9 + Architecture §7.5):
- Declarative partitioning by month on ``changed_at`` is documented as the
  target shape; first-impl ships a single non-partitioned table because
  Alembic-managed partitioning + automatic partition creation is a separate
  operational concern (Architecture §10.2 line 485 — ordering decision
  deferred to migration playbook). The schema declared here is forward
  compatible: switching to declarative partitioning is an Alembic-only
  change with no schema-shape change.

PostgreSQL is the only source of truth for this layer (per user directive
2026-05-08 + Audit fix B-03/B-04).
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB

from database.schema.enums import ActorKind, ChangeType, enum_values
from database.schema.metadata import metadata

_change_type_check = 'change_type IN (' + ', '.join(f"'{v}'" for v in enum_values(ChangeType)) + ')'
_actor_kind_check = 'actor_kind IN (' + ', '.join(f"'{v}'" for v in enum_values(ActorKind)) + ')'


history_log_table = Table(
    'history_log',
    metadata,
    Column('id', BigInteger, primary_key=True, autoincrement=True),
    # FK with ON DELETE SET NULL; case_id may go away but case_id_snapshot remains.
    Column(
        'case_id',
        BigInteger,
        ForeignKey('cases.id', ondelete='SET NULL', name='fk_history_log_case_id'),
        nullable=True,
    ),
    Column('case_id_snapshot', BigInteger, nullable=False),
    Column('changed_by', String(256), nullable=False),
    Column('actor_kind', String(32), nullable=False),
    Column('ip_address', INET, nullable=True),
    Column('scope', String(64), nullable=False),
    Column('correlation_id', String(64), nullable=True),
    Column('request_id', String(64), nullable=True),
    Column('change_type', String(32), nullable=False),
    Column('field_name', String(128), nullable=True),
    Column('old_value', Text, nullable=True),
    Column('new_value', Text, nullable=True),
    Column('payload', JSONB, nullable=True),
    Column(
        'changed_at',
        DateTime(timezone=True),
        nullable=False,
        server_default=text('CURRENT_TIMESTAMP'),
    ),
    CheckConstraint(_change_type_check, name='change_type_enum'),
    CheckConstraint(_actor_kind_check, name='actor_kind_enum'),
    CheckConstraint('length(changed_by) >= 1', name='changed_by_nonempty'),
    Index('ix_history_log_changed_at', 'changed_at'),
    Index('ix_history_log_case_id_snapshot', 'case_id_snapshot'),
    Index('ix_history_log_changed_by', 'changed_by'),
    Index('ix_history_log_scope', 'scope'),
)


__all__ = ['history_log_table']
