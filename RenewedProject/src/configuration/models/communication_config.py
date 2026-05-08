"""``CommunicationConfig`` + ``ReadinessGateConfig`` + ``ConnectionProfile``.

Per Configuration Blueprint §11 (CommunicationConfig) + §11a (ReadinessGateConfig).

CRITICAL invariants:
- ``tls_required`` default True per F-26 (no silent HTTP downgrade).
- ``bearer_token`` is ``SecretStr`` — masked in repr/str.
- ``ReadinessGateConfig`` defaults `5/30/30` per Batch 3 reconciliation
  + Communication Blueprint §24a.3.
- Field names match Communication Blueprint §24a.3 verbatim
  (``retry_after_starting_seconds`` / etc.) — single source of truth.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from configuration.role.default_profiles import Role

# ---------------------------------------------------------------------- #
# Sub-types
# ---------------------------------------------------------------------- #


class RateLimitsConfig(BaseModel):
    """Per-IP / per-token rate limits per Blueprint §11.1."""

    model_config = ConfigDict(frozen=True, strict=True)

    requests_per_minute: int = Field(default=600, ge=1, le=100_000)
    burst_capacity: int = Field(default=60, ge=1, le=10_000)


class TimeoutsConfig(BaseModel):
    """Per-operation timeouts (seconds) per Blueprint §11.1.

    Aligns with Cross-Cutting Reliability primitive's named timeout policies
    (Phase 1 ``RPC_DEFAULT_TIMEOUT`` / ``CHANGE_LOG_POLL_TIMEOUT`` etc.).
    """

    model_config = ConfigDict(frozen=True, strict=True)

    rpc_default_seconds: float = Field(default=30.0, ge=0.1, le=600.0)
    change_log_poll_seconds: float = Field(default=30.0, ge=0.1, le=600.0)


class ConnectionProfile(BaseModel):
    """Client-side connection profile per Architecture §6 row 10.

    Used when client mode connects to a remote server.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    tls_required: bool = Field(
        default=True,
        description='F-26 invariant — TLS required by default; plaintext only via explicit override.',
    )
    fingerprint: str | None = Field(
        default=None,
        description='TLS pinning fingerprint (e.g. ``sha256:abc...``); None to skip pinning.',
    )

    @field_validator('fingerprint')
    @classmethod
    def _validate_fingerprint(cls, value: str | None) -> str | None:
        if value is None:
            return None
        # Format: ``<hash-algo>:<hex>`` per Blueprint §11.5.
        if not re.match(r'^(sha256|sha384|sha512):[0-9a-fA-F]{32,128}$', value):
            raise ValueError(
                "fingerprint must match '<hash-algo>:<hex>' format "
                "(e.g. 'sha256:abc...'); got "
                f'{value!r}'
            )
        return value.lower()


# ---------------------------------------------------------------------- #
# ReadinessGateConfig (Batch 7 / Batch 3 follow-up — canonical typed view)
# ---------------------------------------------------------------------- #


class ReadinessGateConfig(BaseModel):
    """Typed view of ``readiness.*`` Retry-After settings.

    Per Configuration Blueprint §11a + §5.10.2.
    Defaults `5/30/30` align with Batch 3 reconciliation
    (Communication Blueprint §24a.3 + Lifecycle Blueprint §10.8).

    Field names match Communication Blueprint §24a.3 verbatim (Batch 7
    explicit alignment — single source of truth).

    Zero is FORBIDDEN per Blueprint §11a.3 (defeats gate purpose).
    """

    model_config = ConfigDict(frozen=True, strict=True)

    retry_after_starting_seconds: int = Field(
        default=5,
        ge=1,
        le=300,
        description=(
            'Retry-After (seconds) for 503 SERVER_STARTING responses during '
            'startup phase progression.'
        ),
    )
    retry_after_stopping_seconds: int = Field(
        default=30,
        ge=1,
        le=600,
        description=(
            'Retry-After (seconds) for 503 SERVER_STOPPING responses during '
            'shutdown phase. Higher than starting since shutdown is terminal.'
        ),
    )
    retry_after_not_ready_seconds: int = Field(
        default=30,
        ge=1,
        le=600,
        description=(
            'Retry-After (seconds) for 503 SERVER_NOT_READY responses '
            '(init_error / unrecoverable initialization failure — R6-13 / '
            'F-044 preserved).'
        ),
    )


# ---------------------------------------------------------------------- #
# CommunicationConfig (top-level)
# ---------------------------------------------------------------------- #


class CommunicationConfig(BaseModel):
    """Frozen typed Communication configuration.

    Source: Configuration Blueprint §11.1.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    role: Role = Field(description='Active deployment role.')
    server_url: str | None = Field(
        default=None,
        description='Server URL (client mode only).',
    )
    fingerprint: str | None = Field(
        default=None,
        description='TLS pinning fingerprint (client mode).',
    )
    bind_host: str | None = Field(
        default=None,
        description='Server bind host (server mode only).',
    )
    bind_port: int | None = Field(
        default=None,
        description='Server bind port (server mode only).',
    )
    tls_required: bool = Field(
        default=True,
        description='F-26 invariant — default True; plaintext refused on non-loopback unless explicit override.',
    )
    bearer_token: SecretStr | None = Field(
        default=None,
        description='Resolved via SecretProvider; None for standalone (no RPC).',
    )
    rate_limits: RateLimitsConfig = Field(default_factory=RateLimitsConfig)
    request_timeouts: TimeoutsConfig = Field(default_factory=TimeoutsConfig)
    readiness_gate: ReadinessGateConfig = Field(default_factory=ReadinessGateConfig)
