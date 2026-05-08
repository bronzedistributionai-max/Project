"""``IsolationLevel`` — three-state transaction isolation enum.

Per Blueprint §8.2 (Isolation strategy defaults).

Maps directly to SQLAlchemy ``Connection.execution_options(isolation_level=...)``
strings. ``AUTOCOMMIT`` deliberately NOT exposed — Database mandates explicit
transactions per §3.8.
"""

from __future__ import annotations

import enum


class IsolationLevel(enum.Enum):
    """Documented isolation levels (Blueprint §8.2)."""

    READ_COMMITTED = 'READ COMMITTED'
    REPEATABLE_READ = 'REPEATABLE READ'
    SERIALIZABLE = 'SERIALIZABLE'


__all__ = ['IsolationLevel']
