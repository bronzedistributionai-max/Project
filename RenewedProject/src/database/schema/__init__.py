"""``schema/`` — canonical SQLAlchemy MetaData + all table definitions + enums.

Per Blueprint §12.

Public surface:
- ``metadata`` — canonical SQLAlchemy ``MetaData`` instance.
- ``ALL_TABLES`` — FK-ordered tuple for create_all / drop_all.
- Individual table objects (``cases_table``, ``status_meta_table``, etc.).
- Enum value sets (``ChangeType``, ``DataType``, ``IndexStrategy``, ``ActorKind``).
"""

from __future__ import annotations

from database.schema.enums import (
    ActorKind,
    ChangeType,
    DataType,
    IndexStrategy,
    enum_values,
)
from database.schema.metadata import NAMING_CONVENTION, metadata
from database.schema.tables import (
    ALL_TABLES,
    app_settings_table,
    cases_attachments_table,
    cases_table,
    column_meta_table,
    history_log_table,
    status_meta_table,
)

__all__ = [
    'ALL_TABLES',
    'ActorKind',
    'ChangeType',
    'DataType',
    'IndexStrategy',
    'NAMING_CONVENTION',
    'app_settings_table',
    'cases_attachments_table',
    'cases_table',
    'column_meta_table',
    'enum_values',
    'history_log_table',
    'metadata',
    'status_meta_table',
]
