"""PostgreSQL test harness — the only acceptance harness for the Database layer.

Per Blueprint §15.2 + §16.1 step 1 + user directive 2026-05-08:
PostgreSQL is the only source of truth for the Database layer. SQLite is
forbidden as an acceptance test. Earlier SQLite-as-test-dialect logic
(Phase 4 D-04 — REVOKED in `phase_04/02_decisions_log.md` D-24) has been
removed.

Operator setup:
1. Bring up the PostgreSQL test container:
   ``docker compose -f docker-compose.test.yml up -d postgres-test``
   (the container creates ``pg_trgm`` + ``pgcrypto`` extensions via
   ``tests/_db_harness/init_extensions.sql``).
2. Optional — override the connection URL via env var
   ``POSTGRES_TEST_URL`` (e.g. when targeting a remote PG).
3. Run pytest. The harness applies Alembic ``upgrade head`` on first
   connection then yields the engine; per-test transactions roll back
   so tests don't pollute each other.

If PostgreSQL is unreachable, the test session is skipped with a clear
message — there is no SQLite fallback.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

#: Default connection URL — matches `docker-compose.test.yml` test container
#: (port 5433 on the host → 5432 inside the container).
DEFAULT_POSTGRES_TEST_URL = 'postgresql+psycopg://testuser:testpass@localhost:5433/trademark_test'


def get_postgres_test_url() -> str:
    """Return the canonical PostgreSQL test URL.

    Reads env var ``POSTGRES_TEST_URL`` first (operator override for
    remote PG); falls back to the docker-compose default.
    """
    return os.environ.get('POSTGRES_TEST_URL', DEFAULT_POSTGRES_TEST_URL)


def is_postgres_reachable(url: str | None = None, *, timeout_seconds: float = 2.0) -> bool:
    """Return True iff the configured PostgreSQL test instance accepts connections.

    Used by pytest fixtures to decide whether to skip the database test
    session. ``timeout_seconds`` keeps a missing harness from blocking the
    whole test suite.
    """
    target = url or get_postgres_test_url()
    try:
        engine = create_engine(
            target, future=True, connect_args={'connect_timeout': int(timeout_seconds)}
        )
        with engine.connect() as conn:
            conn.execute(text('SELECT 1'))
        engine.dispose()
        return True
    except SQLAlchemyError:
        return False


def reset_database(engine: Engine) -> None:
    """Drop everything in the public schema, then run ``alembic upgrade head``.

    Used by the session-scoped pytest fixture to start each pytest session
    from a known state. The PostgreSQL extensions ``pg_trgm`` + ``pgcrypto``
    are NOT dropped (they live at the database level, not schema level, and
    are pre-installed by ``tests/_db_harness/init_extensions.sql``).
    """
    # Drop+recreate the public schema (cleaner than DROP TABLE … CASCADE for
    # all tables + custom types + indexes).
    with engine.begin() as conn:
        conn.execute(text('DROP SCHEMA public CASCADE'))
        conn.execute(text('CREATE SCHEMA public'))
        conn.execute(text('GRANT ALL ON SCHEMA public TO public'))
    # Run Alembic upgrade head against the freshly-recreated schema. We
    # invoke Alembic programmatically so the test session does not depend
    # on a separate `alembic upgrade head` step.
    _run_alembic_upgrade_head(engine)


def _run_alembic_upgrade_head(engine: Engine) -> None:
    """Programmatically run ``alembic upgrade head`` against ``engine``.

    Loads Alembic config from the project's ``alembic.ini`` but overrides
    the ``sqlalchemy.url`` to point at the test engine.
    """
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    project_root = Path(__file__).resolve().parents[2]
    alembic_ini = project_root / 'alembic.ini'
    cfg = Config(str(alembic_ini))
    # Override URL with the active test engine. ``render_as_string(
    # hide_password=False)`` is required because plain ``str(engine.url)``
    # masks the password as ``***`` for safety — that masked value would
    # cause Alembic's embedded connection to fail with auth errors.
    cfg.set_main_option('sqlalchemy.url', engine.url.render_as_string(hide_password=False))
    command.upgrade(cfg, 'head')


@contextmanager
def session_engine() -> Iterator[Engine]:
    """Context manager yielding the session-scoped engine for the harness.

    Reset on entry, dispose on exit.
    """
    url = get_postgres_test_url()
    engine = create_engine(url, future=True, pool_pre_ping=True)
    try:
        reset_database(engine)
        yield engine
    finally:
        engine.dispose()


__all__ = [
    'DEFAULT_POSTGRES_TEST_URL',
    'get_postgres_test_url',
    'is_postgres_reachable',
    'reset_database',
    'session_engine',
]
