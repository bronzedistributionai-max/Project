"""Tests for ``database.lifecycle.database_lifecycle`` (PostgreSQL).

Per Audit Fix W-07 + B-01/B-02: the SQLite engine factory used during
Phase 4 was REVOKED. ``DatabaseLifecycle`` is now exercised against the
real PostgreSQL test container via a session-scoped engine factory.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from pydantic import SecretStr

from configuration.models.database_config import DatabaseConfig
from database.errors import (
    AlembicVersionMismatchError,
    DatabaseAlreadyInitializedError,
)
from database.lifecycle import DatabaseLifecycle
from tests._db_harness import get_postgres_test_url

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine


def _make_config() -> DatabaseConfig:
    """Build a ``DatabaseConfig`` matching the test harness URL.

    The DatabaseConfig fields don't actually drive the engine factory we
    inject in these tests (the factory ignores config and returns the
    pre-built session engine) — but they need to be valid for Pydantic
    construction.
    """
    return DatabaseConfig(
        host='localhost',
        port=5433,
        database='trademark_test',
        user='testuser',
        password=SecretStr('testpass'),
    )


@pytest.fixture
def pg_engine_factory(engine: Engine):  # type: ignore[no-untyped-def]
    """Engine-factory adapter — returns the session-scoped PG engine.

    DatabaseLifecycle's ``engine_factory`` parameter calls
    ``factory(config, **engine_options)``; we ignore both args and hand
    back the real PG engine the harness already opened.
    """

    def _factory(config: DatabaseConfig, **engine_options: Any) -> Engine:
        del config, engine_options
        return engine

    return _factory


class TestDatabaseLifecycle:
    def test_initialize_then_dispose(self, pg_engine_factory) -> None:  # type: ignore[no-untyped-def]
        lc = DatabaseLifecycle(_make_config(), engine_factory=pg_engine_factory)
        assert lc.started is False
        lc.initialize()
        assert lc.started is True
        assert lc.database is not None
        lc.dispose()
        assert lc.started is False

    def test_double_initialize_raises(self, pg_engine_factory) -> None:  # type: ignore[no-untyped-def]
        lc = DatabaseLifecycle(_make_config(), engine_factory=pg_engine_factory)
        lc.initialize()
        with pytest.raises(DatabaseAlreadyInitializedError):
            lc.initialize()
        lc.dispose()

    def test_dispose_idempotent(self, pg_engine_factory) -> None:  # type: ignore[no-untyped-def]
        lc = DatabaseLifecycle(_make_config(), engine_factory=pg_engine_factory)
        lc.dispose()  # before initialize — no raise
        lc.initialize()
        lc.dispose()
        lc.dispose()  # second call — no raise

    def test_alembic_version_check_passes_when_head_matches(
        self,
        pg_engine_factory,  # type: ignore[no-untyped-def]
    ) -> None:
        # The session engine fixture already ran ``alembic upgrade head`` — the
        # alembic_version row says ``0001_initial``. Validate-only check passes.
        lc = DatabaseLifecycle(
            _make_config(),
            engine_factory=pg_engine_factory,
            expected_alembic_head='0001_initial',
        )
        lc.initialize()
        assert lc.started is True
        lc.dispose()

    def test_alembic_version_check_raises_on_mismatch(
        self,
        pg_engine_factory,  # type: ignore[no-untyped-def]
    ) -> None:
        # Real PG engine has alembic_version row = '0001_initial'; we expect
        # something else → mismatch error.
        lc = DatabaseLifecycle(
            _make_config(),
            engine_factory=pg_engine_factory,
            expected_alembic_head='deadbeef0001',
        )
        with pytest.raises(AlembicVersionMismatchError):
            lc.initialize()


# Sanity check that the harness URL is what we expect for documentation.
def test_postgres_test_url_documented_default() -> None:
    url = get_postgres_test_url()
    assert 'postgresql+psycopg' in url
