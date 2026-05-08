"""``DatabaseConfig`` typed view consumed by Database Phase 4.

Per Configuration Blueprint §10.1 (DatabaseConfig structure).

CRITICAL invariants:
- ``frozen=True`` (immutable post-construction).
- ``password`` field is ``SecretStr`` — masked in repr/str; only
  ``.get_secret_value()`` returns plaintext (audit-tagged for review).
- Database receives this DTO via ``database.initialize(DatabaseConfig)``.
  Database NEVER imports Configuration modules per Blueprint §3.9 + §10.6.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class DatabaseConfig(BaseModel):
    """Frozen typed Database configuration.

    Source: Configuration Blueprint §10.1.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    host: str = Field(min_length=1, description='Database host (PostgreSQL).')
    port: int = Field(default=5432, ge=1, le=65535, description='Database port.')
    database: str = Field(min_length=1, description='Database name.')
    user: str = Field(min_length=1, description='Database user.')
    password: SecretStr = Field(
        description='Database password (resolved via SecretProvider at construction).'
    )
    pool_size: int = Field(default=10, ge=1, le=200, description='Connection pool size.')
    connection_timeout: float = Field(
        default=5.0, ge=0.1, le=600.0, description='Connection timeout (seconds).'
    )
    statement_timeout: float = Field(
        default=30.0, ge=0.1, le=3600.0, description='Per-statement timeout (seconds).'
    )
    db_schema: str = Field(
        default='public',
        min_length=1,
        description=(
            "PostgreSQL schema. Renamed from blueprint's ``schema`` to avoid "
            "shadowing Pydantic's deprecated ``schema()`` method on ``BaseModel``."
        ),
    )
    ssl_mode: str = Field(
        default='prefer', description='PostgreSQL SSL mode (e.g. ``prefer`` / ``require``).'
    )

    @field_validator('ssl_mode')
    @classmethod
    def _validate_ssl_mode(cls, value: str) -> str:
        # PostgreSQL canonical SSL modes per psycopg docs.
        allowed = {'disable', 'allow', 'prefer', 'require', 'verify-ca', 'verify-full'}
        if value not in allowed:
            raise ValueError(f'ssl_mode must be one of {sorted(allowed)}; got {value!r}')
        return value
