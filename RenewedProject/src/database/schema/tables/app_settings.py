"""``app_settings`` table — settings storage adapter (Configuration owns meaning).

Per Blueprint §12.5 + Architecture §7.3 + Manifest §4.5 split.

Columns:
- ``key TEXT PRIMARY KEY`` — hierarchical setting key (Configuration owns
  namespace).
- ``value TEXT NULL`` — raw value (no DEFAULTS — Configuration provides).
- ``generation BIGINT NOT NULL DEFAULT 1`` — incremented on every write
  (stale-read detection per F-027 / DB-02).
- ``updated_at TIMESTAMPTZ`` — last write timestamp.

Constraints:
- ``key`` non-empty.
- ``generation`` monotonically increasing (enforced application-side; the
  CHECK only ensures positivity).
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    String,
    Table,
    Text,
    text,
)

from database.schema.metadata import metadata

app_settings_table = Table(
    'app_settings',
    metadata,
    Column('key', String(256), primary_key=True),
    Column('value', Text, nullable=True),
    Column('generation', BigInteger, nullable=False, server_default=text('1')),
    Column(
        'updated_at',
        DateTime(timezone=True),
        nullable=False,
        server_default=text('CURRENT_TIMESTAMP'),
    ),
    CheckConstraint('length(key) >= 1', name='key_nonempty'),
    CheckConstraint('generation >= 1', name='generation_positive'),
)


__all__ = ['app_settings_table']
