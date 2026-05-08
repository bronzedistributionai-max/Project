"""Step 7 — ``DatabaseConfigProvider`` Protocol.

Per Configuration Blueprint §10.1 + roadmap line 42.

Phase 2 ships the Protocol. The concrete (which composes Registry + secrets
to produce the typed ``DatabaseConfig``) lives in Phase 9 (Lifecycle
composition root). Database receives the produced ``DatabaseConfig`` via
``database.initialize(...)`` per Blueprint §10.5.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from configuration.models.database_config import DatabaseConfig


@runtime_checkable
class DatabaseConfigProvider(Protocol):
    """Produces the frozen typed ``DatabaseConfig``.

    Source: Configuration Blueprint §10.

    Concrete implementations:
    - Phase 9 ``DefaultDatabaseConfigProvider`` (Lifecycle): reads
      ``LocalMachineConfig`` host/port/database/user fields, retrieves
      ``database.password`` from ``SecretProvider``, constructs frozen DTO.

    Failure modes (per Blueprint §10.7):
    - Missing required field → ``ConfigError``.
    - Missing required secret → ``SecretUnavailableError``.
    - Pydantic validation failure → ``ValidationError``.
    """

    def get_database_config(self) -> DatabaseConfig:
        """Return the frozen ``DatabaseConfig`` for the active role.

        The returned DTO carries the resolved ``password`` as ``SecretStr``
        (masked in logs). Database internal code uses ``.get_secret_value()``
        only at the PostgreSQL connect call (audit-logged).
        """
        ...
