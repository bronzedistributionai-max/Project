"""``cases_attachments`` table — file path metadata only (no BLOB).

Per Blueprint §12.7 + Architecture §7.7.

NOTE (Phase 4 D-01 + Architecture §3.1): file system operations are owned
by Services & Jobs / file_manager. This table stores ONLY metadata
references — never file content.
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

from database.schema.metadata import metadata

cases_attachments_table = Table(
    'cases_attachments',
    metadata,
    Column('id', BigInteger, primary_key=True, autoincrement=True),
    Column(
        'case_id',
        BigInteger,
        ForeignKey('cases.id', ondelete='CASCADE', name='fk_attachments_case_id'),
        nullable=False,
    ),
    Column('file_path', Text, nullable=False),
    Column('mime_type', String(128), nullable=True),
    Column('size_bytes', BigInteger, nullable=True),
    Column(
        'created_at',
        DateTime(timezone=True),
        nullable=False,
        server_default=text('CURRENT_TIMESTAMP'),
    ),
    Column('deleted_at', DateTime(timezone=True), nullable=True),
    CheckConstraint('size_bytes IS NULL OR size_bytes >= 0', name='size_bytes_non_negative'),
    Index('ix_cases_attachments_case_id', 'case_id'),
)


__all__ = ['cases_attachments_table']
