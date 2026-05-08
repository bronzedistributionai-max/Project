"""Step 11 — ``TokenProvider`` Protocol.

Per Configuration Blueprint §11.

Phase 7 (Communication) consumes via injection. Communication NEVER
imports SecretProvider directly per Blueprint §11.12.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from configuration.secrets.secret_value import SecretValue


@runtime_checkable
class TokenProvider(Protocol):
    """Provides bearer / pairing tokens to Communication.

    Source: Configuration Blueprint §11 + §11.6 + §11.7.

    The Provider hides ``SecretProvider`` from Communication consumers
    per Blueprint §11.12 («Communication does NOT own secret storage —
    consumes via injection»).
    """

    def get_bearer_token(self) -> SecretValue:
        """Return the active bearer token (``SecretStr`` masked).

        Required for server + client roles. Standalone returns empty value
        (degraded).

        Raises:
            SecretUnavailableError: required secret missing at boot
                (per Blueprint §11.10).
        """
        ...

    def get_pairing_token(self) -> SecretValue:
        """Return the transient pairing invite token (server role).

        Returns empty ``SecretValue`` if no active pairing token exists.

        Raises:
            SecretBackendError: secret backend failed.
        """
        ...
