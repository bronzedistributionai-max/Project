"""Initial canonical schema (PostgreSQL).

Per Blueprint §13.2 line 1133 — single canonical revision (NOT historical
replay of 24 SQLite migrations). Q-01 closure: no legacy data; this is the
fresh-baseline schema.

This revision creates (in this order):
1. PostgreSQL extensions ``pg_trgm`` + ``pgcrypto`` (CREATE EXTENSION IF NOT EXISTS).
2. ``status_meta`` table + indexes.
3. ``cases`` table + JSONB structural CHECK + indexes.
4. ``column_meta`` table + indexes.
5. ``history_log`` table + indexes.
6. ``cases_attachments`` table + indexes.
7. ``app_settings`` table.
8. pg_trgm GIN partial index on ``cases.user_fields::text``
   (Blueprint §11.1 + §11.3 — tombstone-aware via ``WHERE deleted_at IS NULL``).

Per Audit Fix R-05: this revision uses canonical Alembic ``op.create_table``
+ ``op.create_index`` + ``op.create_check_constraint`` instead of
``metadata.create_all`` so:
- ``alembic downgrade base`` works correctly (explicit DROP order).
- Future revisions can autogenerate diffs against a stable baseline.
- DDL is reviewable + replayable independently of Python imports.

Revision ID: 0001_initial
Revises:
Create Date: 2026-05-08
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import INET, JSONB

# revision identifiers, used by Alembic.
revision: str = '0001_initial'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Closed-list enum values (must match `database.schema.enums`).
_DATA_TYPE_VALUES = ('boolean', 'date', 'number', 'text')
_INDEX_STRATEGY_VALUES = (
    'generated_btree',
    'generated_trigram',
    'gin_jsonb',
    'none',
)
_CHANGE_TYPE_VALUES = (
    'BATCH_UPDATE',
    'HARD_DELETE',
    'INSERT',
    'NOTIFY',
    'RESTORE',
    'SOFT_DELETE',
    'UPDATE',
)
_ACTOR_KIND_VALUES = (
    'api_token',
    'maintenance',
    'rpc_caller',
    'scheduler',
    'system',
    'user',
)


def _enum_check(column: str, values: tuple[str, ...]) -> str:
    return f'{column} IN (' + ', '.join(f"'{v}'" for v in values) + ')'


def upgrade() -> None:
    """Create the canonical schema (PostgreSQL only)."""
    # 1. Required extensions.
    op.execute(sa.text('CREATE EXTENSION IF NOT EXISTS pg_trgm'))
    op.execute(sa.text('CREATE EXTENSION IF NOT EXISTS pgcrypto'))

    # 2. status_meta.
    op.create_table(
        'status_meta',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('scope', sa.String(64), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('color', sa.String(16), nullable=True),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('length(name) BETWEEN 1 AND 100', name='ck_status_meta_name_length'),
    )
    op.create_index('ix_status_meta_scope_id', 'status_meta', ['scope', 'id'])
    # Partial unique index on (scope, lower(name)) for alive rows.
    op.execute(
        sa.text(
            'CREATE UNIQUE INDEX uq_status_meta_scope_name_alive '
            'ON status_meta (scope, lower(name)) '
            'WHERE deleted_at IS NULL'
        )
    )

    # 3. cases.
    op.create_table(
        'cases',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('scope', sa.String(64), nullable=False),
        sa.Column(
            'status_id',
            sa.BigInteger(),
            sa.ForeignKey('status_meta.id', name='fk_cases_status_id'),
            nullable=True,
        ),
        sa.Column(
            'user_fields',
            JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column('version', sa.BigInteger(), nullable=False, server_default=sa.text('1')),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
        sa.Column(
            'notified_today',
            sa.Integer(),
            nullable=False,
            server_default=sa.text('0'),
        ),
        sa.Column('last_notification_date', sa.DateTime(timezone=True), nullable=True),
        sa.Column('deadline', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "jsonb_typeof(user_fields) = 'object'",
            name='ck_cases_user_fields_is_object',
        ),
        sa.CheckConstraint('version >= 1', name='ck_cases_version_positive'),
        sa.CheckConstraint('notified_today IN (0, 1)', name='ck_cases_notified_today_bool'),
    )
    op.create_index(
        'ix_cases_scope_deleted_status',
        'cases',
        ['scope', 'deleted_at', 'status_id'],
    )
    op.create_index(
        'ix_cases_scope_deleted_deadline',
        'cases',
        ['scope', 'deleted_at', 'deadline'],
    )
    op.create_index('ix_cases_status_id', 'cases', ['status_id'])

    # 4. column_meta.
    op.create_table(
        'column_meta',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('scope', sa.String(64), nullable=False),
        sa.Column('field_name', sa.String(128), nullable=False),
        sa.Column('data_type', sa.String(16), nullable=False),
        sa.Column(
            'is_essential',
            sa.Boolean(),
            nullable=False,
            server_default=sa.text('FALSE'),
        ),
        sa.Column('essential_role', sa.String(64), nullable=True),
        sa.Column('display_name', sa.String(256), nullable=True),
        sa.Column('validation_rules', JSONB(), nullable=True),
        sa.Column(
            'generation',
            sa.BigInteger(),
            nullable=False,
            server_default=sa.text('1'),
        ),
        sa.Column(
            'index_strategy',
            sa.String(32),
            nullable=False,
            server_default=sa.text("'none'"),
        ),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            _enum_check('data_type', _DATA_TYPE_VALUES),
            name='ck_column_meta_data_type_enum',
        ),
        sa.CheckConstraint(
            _enum_check('index_strategy', _INDEX_STRATEGY_VALUES),
            name='ck_column_meta_index_strategy_enum',
        ),
        sa.CheckConstraint('generation >= 1', name='ck_column_meta_generation_positive'),
    )
    op.execute(
        sa.text(
            'CREATE UNIQUE INDEX uq_column_meta_scope_field_alive '
            'ON column_meta (scope, field_name) '
            'WHERE deleted_at IS NULL'
        )
    )
    op.create_index('ix_column_meta_scope', 'column_meta', ['scope'])

    # 5. history_log.
    op.create_table(
        'history_log',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            'case_id',
            sa.BigInteger(),
            sa.ForeignKey('cases.id', ondelete='SET NULL', name='fk_history_log_case_id'),
            nullable=True,
        ),
        sa.Column('case_id_snapshot', sa.BigInteger(), nullable=False),
        sa.Column('changed_by', sa.String(256), nullable=False),
        sa.Column('actor_kind', sa.String(32), nullable=False),
        sa.Column('ip_address', INET(), nullable=True),
        sa.Column('scope', sa.String(64), nullable=False),
        sa.Column('correlation_id', sa.String(64), nullable=True),
        sa.Column('request_id', sa.String(64), nullable=True),
        sa.Column('change_type', sa.String(32), nullable=False),
        sa.Column('field_name', sa.String(128), nullable=True),
        sa.Column('old_value', sa.Text(), nullable=True),
        sa.Column('new_value', sa.Text(), nullable=True),
        sa.Column('payload', JSONB(), nullable=True),
        sa.Column(
            'changed_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
        sa.CheckConstraint(
            _enum_check('change_type', _CHANGE_TYPE_VALUES),
            name='ck_history_log_change_type_enum',
        ),
        sa.CheckConstraint(
            _enum_check('actor_kind', _ACTOR_KIND_VALUES),
            name='ck_history_log_actor_kind_enum',
        ),
        sa.CheckConstraint('length(changed_by) >= 1', name='ck_history_log_changed_by_nonempty'),
    )
    op.create_index('ix_history_log_changed_at', 'history_log', ['changed_at'])
    op.create_index('ix_history_log_case_id_snapshot', 'history_log', ['case_id_snapshot'])
    op.create_index('ix_history_log_changed_by', 'history_log', ['changed_by'])
    op.create_index('ix_history_log_scope', 'history_log', ['scope'])

    # 6. cases_attachments.
    op.create_table(
        'cases_attachments',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            'case_id',
            sa.BigInteger(),
            sa.ForeignKey('cases.id', ondelete='CASCADE', name='fk_attachments_case_id'),
            nullable=False,
        ),
        sa.Column('file_path', sa.Text(), nullable=False),
        sa.Column('mime_type', sa.String(128), nullable=True),
        sa.Column('size_bytes', sa.BigInteger(), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            'size_bytes IS NULL OR size_bytes >= 0',
            name='ck_cases_attachments_size_bytes_non_negative',
        ),
    )
    op.create_index('ix_cases_attachments_case_id', 'cases_attachments', ['case_id'])

    # 7. app_settings.
    op.create_table(
        'app_settings',
        sa.Column('key', sa.String(256), primary_key=True),
        sa.Column('value', sa.Text(), nullable=True),
        sa.Column(
            'generation',
            sa.BigInteger(),
            nullable=False,
            server_default=sa.text('1'),
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
        sa.CheckConstraint('length(key) >= 1', name='ck_app_settings_key_nonempty'),
        sa.CheckConstraint('generation >= 1', name='ck_app_settings_generation_positive'),
    )

    # 8. pg_trgm GIN partial index on cases.user_fields::text.
    # Blueprint §11.1 line 944-948 + §11.3 (tombstone-aware partial index).
    op.execute(
        sa.text(
            'CREATE INDEX ix_cases_user_fields_trgm '
            'ON cases USING GIN ((user_fields::text) gin_trgm_ops) '
            'WHERE deleted_at IS NULL'
        )
    )


def downgrade() -> None:
    """Drop the canonical schema in reverse FK order.

    Per Blueprint §13.6: production cutover does NOT reverse — this
    downgrade is for dev/test fixtures + Alembic round-trip verification.
    """
    op.execute(sa.text('DROP INDEX IF EXISTS ix_cases_user_fields_trgm'))
    op.drop_table('app_settings')
    op.drop_index('ix_cases_attachments_case_id', table_name='cases_attachments')
    op.drop_table('cases_attachments')
    op.drop_index('ix_history_log_scope', table_name='history_log')
    op.drop_index('ix_history_log_changed_by', table_name='history_log')
    op.drop_index('ix_history_log_case_id_snapshot', table_name='history_log')
    op.drop_index('ix_history_log_changed_at', table_name='history_log')
    op.drop_table('history_log')
    op.drop_index('ix_column_meta_scope', table_name='column_meta')
    op.execute(sa.text('DROP INDEX IF EXISTS uq_column_meta_scope_field_alive'))
    op.drop_table('column_meta')
    op.drop_index('ix_cases_status_id', table_name='cases')
    op.drop_index('ix_cases_scope_deleted_deadline', table_name='cases')
    op.drop_index('ix_cases_scope_deleted_status', table_name='cases')
    op.drop_table('cases')
    op.execute(sa.text('DROP INDEX IF EXISTS uq_status_meta_scope_name_alive'))
    op.drop_index('ix_status_meta_scope_id', table_name='status_meta')
    op.drop_table('status_meta')
    # Note: extensions are NOT dropped — other tables / databases on the
    # cluster may rely on them. Operator can DROP EXTENSION manually if needed.
