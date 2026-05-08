"""``SecretProvider`` Protocol + DPAPI / Fernet backends + entropy + cache integrity.

Per Configuration Architecture §6.3 + §13 + Blueprint §6.3 + §7.

CRITICAL invariants:
- F-004 entropy lock — CRITICAL, DO NOT loosen.
- F-27 per-install entropy 32-byte.
- F-027 SHA-256 cache integrity.
- Plaintext PROHIBITED for required secrets.
- MAIN-14 plaintext token validation post-decrypt (≥ 32 chars).
- CFG-SEC-01 sentry user salt per-install entropy.
"""

from __future__ import annotations

from configuration.secrets.cache_integrity import (
    cache_integrity_digest,
    verify_cache_integrity,
)
from configuration.secrets.default_secret_provider import (
    DefaultSecretProvider,
    create_default_secret_provider,
)
from configuration.secrets.entropy import (
    EntropyManager,
    default_entropy_path,
)
from configuration.secrets.fernet_backend import FernetBackend
from configuration.secrets.secret_provider import SecretBackend, SecretProvider
from configuration.secrets.secret_value import SecretValue

__all__ = [
    'DefaultSecretProvider',
    'EntropyManager',
    'FernetBackend',
    'SecretBackend',
    'SecretProvider',
    'SecretValue',
    'cache_integrity_digest',
    'create_default_secret_provider',
    'default_entropy_path',
    'verify_cache_integrity',
]
