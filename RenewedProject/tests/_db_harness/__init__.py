"""PostgreSQL test harness for the Database layer.

Per user directive 2026-05-08 + Blueprint §15.2: PostgreSQL is the only
acceptance harness for the Database layer. SQLite is forbidden as an
acceptance test (Phase 4 D-04 REVOKED in
`phase_04/02_decisions_log.md` D-24).

Public surface:
- ``get_postgres_test_url`` — env-aware test URL.
- ``is_postgres_reachable`` — fast probe used by fixtures.
- ``reset_database`` + ``session_engine`` — session-scoped reset + Alembic.
"""

from __future__ import annotations

from tests._db_harness.postgres_harness import (
    DEFAULT_POSTGRES_TEST_URL,
    get_postgres_test_url,
    is_postgres_reachable,
    reset_database,
    session_engine,
)

__all__ = [
    'DEFAULT_POSTGRES_TEST_URL',
    'get_postgres_test_url',
    'is_postgres_reachable',
    'reset_database',
    'session_engine',
]
