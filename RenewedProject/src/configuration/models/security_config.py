"""``SecurityConfig`` typed view per Architecture §7.1.

Aggregates security-sensitive policy decisions (TLS, secret store backend
choice, plaintext_prohibited).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class SecurityConfig(BaseModel):
    """Frozen security policy view.

    Source: Configuration Architecture §7.1 (SecurityConfig description).
    """

    model_config = ConfigDict(frozen=True, strict=True)

    tls_required: bool = Field(
        default=True,
        description='F-26 invariant — TLS required by default for non-loopback connections.',
    )
    secret_backend: str = Field(
        default='auto',
        description=(
            "SecretProvider backend selection: 'auto' (probe order: DPAPI → Fernet), "
            "'dpapi' (force Windows DPAPI), 'fernet' (force encrypted-file fallback)."
        ),
    )
    plaintext_prohibited: bool = Field(
        default=True,
        description=(
            'Plaintext PROHIBITED for required secrets per Blueprint §3.6. '
            'Dev-mode override only via TRADEM_ALLOW_PLAINTEXT_SECRETS=1 + non-frozen + non-required.'
        ),
    )
