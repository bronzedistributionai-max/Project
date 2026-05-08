"""``DatabaseLifecycle`` — Startable / Stoppable composition surface.

Per Architecture §12.2.2 + Blueprint §6.3.

Owns the boot sequence:
1. ``initialize()`` — construct DatabaseEngine + (optionally) validate
   ``alembic_version`` row against expected head revision.
2. ``dispose()`` — drain pool + close connections.

Lifecycle composition root (Phase 9) constructs this with the resolved
``DatabaseConfig`` + the head revision string. Validation-only check at
boot per A5 baseline (NO auto-migrations).
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from configuration.models.database_config import DatabaseConfig
from database.engine.database_engine import DatabaseEngine
from database.errors import (
    AlembicVersionMismatchError,
    DatabaseAlreadyInitializedError,
)

if TYPE_CHECKING:
    from collections.abc import Callable


class DatabaseLifecycle:
    """Composition surface owning the DatabaseEngine boot/shutdown sequence.

    Args:
        config: Frozen ``DatabaseConfig`` (Phase 2).
        expected_alembic_head: Optional head revision string. When set, the
            ``initialize()`` method runs a validate-only check post-engine
            creation; mismatch → ``AlembicVersionMismatchError`` (fail-loud
            per Blueprint §6.3 + A5 line 45).
        engine_factory: Test override for the SQLAlchemy engine factory.
    """

    def __init__(
        self,
        config: DatabaseConfig,
        *,
        expected_alembic_head: str | None = None,
        engine_factory: Callable[..., object] | None = None,
    ) -> None:
        self._config = config
        self._expected_head = expected_alembic_head
        self._engine_factory = engine_factory
        self._lock = threading.RLock()
        self._database: DatabaseEngine | None = None
        self._started = False

    @property
    def started(self) -> bool:
        with self._lock:
            return self._started

    @property
    def database(self) -> DatabaseEngine:
        with self._lock:
            if self._database is None:
                raise DatabaseAlreadyInitializedError(
                    'DatabaseLifecycle.initialize() must be called first'
                )
            return self._database

    def initialize(self) -> None:
        """Construct the DatabaseEngine + validate alembic_version (optional)."""
        with self._lock:
            if self._started:
                raise DatabaseAlreadyInitializedError(
                    'DatabaseLifecycle.initialize() already invoked'
                )
            self._database = DatabaseEngine(
                self._config,
                engine_factory=self._engine_factory,
            )
            self._database.initialize()
            if self._expected_head is not None:
                self._validate_alembic_version()
            self._started = True

    def dispose(self) -> None:
        """Drain pool + close connections. Idempotent."""
        with self._lock:
            if self._database is not None:
                self._database.dispose()
                self._database = None
            self._started = False

    def _validate_alembic_version(self) -> None:
        """Compare ``alembic_version.version_num`` to expected head.

        Per Blueprint §6.3: validate-only — fail-loud on mismatch; do NOT
        auto-upgrade. The Alembic version table may not exist yet on a
        brand-new database; that is treated as a separate failure mode.
        """
        from sqlalchemy import text

        assert self._database is not None
        try:
            with self._database.sqlalchemy_engine.connect() as conn:
                result = conn.execute(text('SELECT version_num FROM alembic_version'))
                row = result.first()
        except Exception as exc:
            raise AlembicVersionMismatchError(
                'alembic_version table missing or unreadable; '
                'run `alembic upgrade head` manually before starting the application'
            ) from exc
        if row is None:
            raise AlembicVersionMismatchError(
                'alembic_version table is empty; run `alembic upgrade head`'
            )
        actual = str(row[0])
        if actual != self._expected_head:
            raise AlembicVersionMismatchError(
                f'alembic_version mismatch: expected={self._expected_head!r} '
                f'actual={actual!r}; operator must run `alembic upgrade head`'
            )


__all__ = ['DatabaseLifecycle']
