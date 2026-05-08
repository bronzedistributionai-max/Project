"""pg_trgm SQL helpers — extension creation + similarity expressions.

Per Blueprint §11 + A2 baseline lines 31, 47.

Helpers:
- ``ensure_pg_trgm_installed(connection)`` — DDL idempotent ``CREATE EXTENSION``.
- ``trigram_similarity(column, query)`` — SQLAlchemy expression for
  ``similarity(column, query)`` ranking.
- ``trigram_match(column, query, threshold)`` — boolean ``column %% query``
  pg_trgm similarity operator.

These helpers fail-loud on non-PostgreSQL dialects per Blueprint §11.6
line 987.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, text

from database.errors import SearchExtensionMissingError

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement
    from sqlalchemy.engine import Connection


def ensure_pg_trgm_installed(connection: Connection) -> None:
    """Ensure ``pg_trgm`` extension is installed on the active database.

    Per Blueprint §11.6: idempotent ``CREATE EXTENSION IF NOT EXISTS pg_trgm``;
    fail-loud on non-PostgreSQL connections.

    Args:
        connection: Active SQLAlchemy connection.

    Raises:
        SearchExtensionMissingError: dialect is NOT PostgreSQL.
    """
    if connection.dialect.name != 'postgresql':
        raise SearchExtensionMissingError(
            f'pg_trgm requires PostgreSQL; current dialect = {connection.dialect.name!r}'
        )
    connection.execute(text('CREATE EXTENSION IF NOT EXISTS pg_trgm'))


def trigram_similarity(column: ColumnElement[str], query: str) -> ColumnElement[float]:
    """SQLAlchemy expression for ``similarity(column, query)`` (PostgreSQL only)."""
    return func.similarity(column, query)


def trigram_match(column: ColumnElement[str], query: str) -> ColumnElement[bool]:
    """SQLAlchemy expression for the ``%%`` operator (PostgreSQL only)."""
    # Use op('%%') for the pg_trgm "is similar enough" operator.
    return column.op('%%')(query)


__all__ = [
    'ensure_pg_trgm_installed',
    'trigram_match',
    'trigram_similarity',
]
