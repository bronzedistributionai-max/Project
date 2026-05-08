"""``tables/`` — canonical SQLAlchemy table definitions.

Per Blueprint §12 (Schema Direction Blueprint).

Importing this module registers every table on the canonical ``metadata``.
"""

from __future__ import annotations

from database.schema.tables.app_settings import app_settings_table
from database.schema.tables.attachments import cases_attachments_table
from database.schema.tables.cases import cases_table
from database.schema.tables.column_meta import column_meta_table
from database.schema.tables.history_log import history_log_table
from database.schema.tables.status_meta import status_meta_table

#: Canonical ordering for create_all / DROP statements (FK-aware).
ALL_TABLES = (
    status_meta_table,
    column_meta_table,
    cases_table,
    history_log_table,
    cases_attachments_table,
    app_settings_table,
)


__all__ = [
    'ALL_TABLES',
    'app_settings_table',
    'cases_attachments_table',
    'cases_table',
    'column_meta_table',
    'history_log_table',
    'status_meta_table',
]
