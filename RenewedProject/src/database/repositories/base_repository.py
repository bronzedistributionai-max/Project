"""``_BaseRepository`` — shared internals for Repository implementations.

Provides:
- ``_engine`` reference for non-transactional reads.
- Helpers that translate SQLAlchemy ``IntegrityError`` to typed Database errors
  (``ForeignKeyViolationError`` / ``UniqueViolationError`` / ``ConstraintViolationError``).
- ``_active_connection_for_read`` — opens a short connection for read-only queries.

Each concrete Repository inherits from this base and implements its own
contract via SQLAlchemy 2.0 Core (NO ORM/Session per A4).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from database.errors import (
    ConstraintViolationError,
    DatabaseError,
    ForeignKeyViolationError,
    SerializationFailureError,
    UniqueViolationError,
)

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine


def _classify_integrity(error: IntegrityError) -> DatabaseError:
    """Map SQLAlchemy IntegrityError into our typed-error hierarchy.

    Heuristics inspect the underlying psycopg error message text. The
    PostgreSQL driver surfaces canonical wording ("violates foreign key
    constraint", "duplicate key value violates unique constraint", etc.)
    so substring matching against the lowercased message is sufficient
    for distinguishing FK / UNIQUE / generic CHECK violations.
    """
    text = str(error.orig).lower() if error.orig else str(error).lower()
    if 'foreign key' in text or 'fk_' in text:
        return (
            ForeignKeyViolationError(str(error.orig))
            if error.orig
            else ForeignKeyViolationError(str(error))
        )
    if 'unique' in text or 'duplicate key' in text:
        return (
            UniqueViolationError(str(error.orig))
            if error.orig
            else UniqueViolationError(str(error))
        )
    return (
        ConstraintViolationError(str(error.orig))
        if error.orig
        else ConstraintViolationError(str(error))
    )


def translate_sqlalchemy_error(error: SQLAlchemyError) -> DatabaseError:
    """Convert a SQLAlchemyError to the appropriate typed Database error."""
    if isinstance(error, IntegrityError):
        return _classify_integrity(error)
    if isinstance(error, OperationalError):
        # Detect PostgreSQL serialization failure (sqlstate 40001).
        text = str(error.orig).lower() if error.orig else str(error).lower()
        if '40001' in text or 'could not serialize' in text:
            return SerializationFailureError(str(error.orig) if error.orig else str(error))
    return DatabaseError(f'{type(error).__name__}: {error}')


class _BaseRepository:
    """Shared base. Concrete Repositories receive ``Engine`` via constructor."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        return self._engine


__all__ = ['_BaseRepository', 'translate_sqlalchemy_error']
