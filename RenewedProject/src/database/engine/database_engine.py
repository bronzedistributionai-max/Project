"""``DatabaseEngine`` — private singleton owned by Lifecycle (Phase 9).

Per Blueprint §6.1 + §6.6 + §6.7:
- **Engine creation**: Lifecycle calls ``DatabaseEngine.initialize(config)`` on boot.
- **Configuration injection**: ``DatabaseConfig`` (Pydantic frozen, Phase 2) is the
  ONLY input; Database does NOT import Configuration runtime.
- **Private**: NOT exposed via getter; NOT importable as a module-level singleton
  outside Database. Repositories receive ``DatabaseEngine`` via constructor injection.
- **Disposed**: Lifecycle calls ``dispose()`` on shutdown to drain pool.

Phase 4 D-07.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

from configuration.models.database_config import DatabaseConfig
from database.engine.isolation_level import IsolationLevel
from database.engine.transaction_context import TransactionContext
from database.errors import (
    DatabaseAlreadyInitializedError,
    DatabaseNotInitializedError,
)

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine


def _build_url(config: DatabaseConfig) -> str:
    """Build a SQLAlchemy connection URL from a frozen ``DatabaseConfig``.

    Format: ``postgresql+psycopg://user:password@host:port/database`` (per A3 line 13).
    Special characters in password are URL-encoded.
    """
    from urllib.parse import quote_plus

    user = quote_plus(config.user)
    password = quote_plus(config.password.get_secret_value())
    return f'postgresql+psycopg://{user}:{password}@{config.host}:{config.port}/{config.database}'


def _create_engine_default(config: DatabaseConfig, **engine_options: Any) -> Engine:
    """Default Engine factory — uses SQLAlchemy 2.0 ``create_engine``.

    Connection string built from ``DatabaseConfig`` per A3 baseline.
    Pool size + statement timeout from config.
    """
    from sqlalchemy import create_engine

    options: dict[str, Any] = {
        'pool_size': config.pool_size,
        'pool_timeout': config.connection_timeout,
        'pool_pre_ping': True,
        'future': True,
        # Per A4 baseline: SQLAlchemy 2.0 future API is the default;
        # `future=True` no longer needs to be set, kept for explicitness.
    }
    options.update(engine_options)
    url = _build_url(config)
    return create_engine(url, **options)


class DatabaseEngine:
    """Database engine + pool composition surface.

    Args:
        config: Frozen ``DatabaseConfig`` (Phase 2).
        engine_factory: Optional override producing a SQLAlchemy ``Engine``
            from the config. Lifecycle composition root passes the canonical
            PostgreSQL factory; the override exists so tests can inject a
            pre-built ``Engine`` pointing at a PostgreSQL test container.
        engine_options: Extra kwargs forwarded to the factory.

    Lifecycle:
        - ``initialize()`` constructs the Engine + pool.
        - ``dispose()`` drains pool + closes connections.
        - ``transaction(...)`` returns a fresh ``TransactionContext`` per call.
    """

    def __init__(
        self,
        config: DatabaseConfig,
        *,
        engine_factory: Any = None,  # Callable[[DatabaseConfig, **Any], Engine] | None
        engine_options: dict[str, Any] | None = None,
    ) -> None:
        self._config = config
        self._factory = engine_factory or _create_engine_default
        self._options = dict(engine_options or {})
        self._lock = threading.RLock()
        self._engine: Engine | None = None
        self._initialized = False

    # ─────────────────────────────────────────────────────────────────
    # Lifecycle
    # ─────────────────────────────────────────────────────────────────

    @property
    def initialized(self) -> bool:
        with self._lock:
            return self._initialized

    @property
    def config(self) -> DatabaseConfig:
        return self._config

    def initialize(self) -> None:
        """Construct the SQLAlchemy Engine + pool.

        Idempotent only when called twice consecutively before any disposal —
        we intentionally raise on duplicate calls so misuse surfaces loudly.
        """
        with self._lock:
            if self._initialized:
                raise DatabaseAlreadyInitializedError(
                    'DatabaseEngine.initialize() called twice — Lifecycle ordering bug'
                )
            self._engine = self._factory(self._config, **self._options)
            self._initialized = True

    def dispose(self) -> None:
        """Drain pool + close all connections. Idempotent."""
        with self._lock:
            if not self._initialized:
                return
            if self._engine is not None:
                self._engine.dispose()
            self._engine = None
            self._initialized = False

    # ─────────────────────────────────────────────────────────────────
    # Public API
    # ─────────────────────────────────────────────────────────────────

    @property
    def sqlalchemy_engine(self) -> Engine:
        """Access the underlying SQLAlchemy Engine.

        DO NOT export this attribute beyond Database internals (Blueprint §6.6).
        Repository implementations consume it via their own constructor injection.
        """
        if not self._initialized or self._engine is None:
            raise DatabaseNotInitializedError(
                'DatabaseEngine.initialize() must be called before access'
            )
        return self._engine

    def transaction(
        self,
        *,
        isolation: IsolationLevel = IsolationLevel.READ_COMMITTED,
    ) -> TransactionContext:
        """Open a new transaction context.

        Returns a ``TransactionContext`` ready to be used as a context manager:
        ``with engine.transaction() as tx: ...``.
        """
        return TransactionContext(self.sqlalchemy_engine, isolation=isolation)


__all__ = ['DatabaseEngine']
