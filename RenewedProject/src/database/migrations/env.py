"""Alembic env.py — SQLAlchemy 2.0 Core + canonical metadata.

Per A5 baseline + Blueprint §5 + §6.3 + §13.

Configuration:
- ``target_metadata`` = ``database.schema.metadata`` (canonical MetaData).
- Online + offline modes supported (``alembic upgrade head``,
  ``alembic upgrade head --sql`` for offline DDL inspection).
- Pre-migration backup hook: caller's responsibility (Blueprint §13.1).
- Auto-startup forbidden (per A5 line 44 + §6.3).

Connection URL:
- Default: read from ``alembic.ini``'s ``sqlalchemy.url``.
- Override: pass via ``-x url=<url>`` on CLI for dynamic environments.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# Import the canonical MetaData so autogenerate sees every table.
from database.schema import metadata as target_metadata

# Alembic Config object provides access to the .ini values.
config = context.config

# Configure Python logging from alembic.ini ([loggers] section).
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    Generates DDL strings instead of issuing them on a live connection.
    Useful for ``alembic upgrade head --sql`` review.
    """
    url = config.get_main_option('sqlalchemy.url')
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={'paramstyle': 'named'},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode against a live engine."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix='sqlalchemy.',
        poolclass=pool.NullPool,
        future=True,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
