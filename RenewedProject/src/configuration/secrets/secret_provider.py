"""``SecretProvider`` Protocol + ``SecretBackend`` Protocol.

Per Configuration Architecture §7.3 + Blueprint §7.

Backend opaque to consumer; ``SecretProvider`` selects backend at boot
based on availability + ``SecurityConfig.secret_backend`` preference.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from configuration.secrets.secret_value import SecretValue


@runtime_checkable
class SecretBackend(Protocol):
    """Single-backend secret persistence Protocol.

    Concrete backends:
    - ``DPAPIBackend`` — Windows DPAPI (pywin32). Available only when
      ``sys.platform == 'win32'`` AND pywin32 is installed.
    - ``FernetBackend`` — Cross-platform Fernet (AES-128-CBC + HMAC-SHA256)
      + scrypt KDF. Always available.
    - (future) ``KeyringBackend`` — Cross-platform OS credential store via
      ``keyring`` library (Open Question §23).
    """

    @property
    def name(self) -> str:
        """Self-describing prefix (e.g. ``'dpapi'`` / ``'fernet'``)."""
        ...

    def is_available(self) -> bool:
        """Return True iff this backend can be used on the current platform.

        Probed at boot; result cached for process lifetime.
        """
        ...

    def encrypt(self, plaintext: bytes) -> bytes:
        """Encrypt ``plaintext`` and return self-describing ciphertext.

        The returned bytes start with ``b'<name>:'`` prefix per §7.4 so
        callers can detect which backend produced the value.

        Raises:
            SecretBackendError: backend operation failed.
        """
        ...

    def decrypt(self, ciphertext: bytes) -> bytes:
        """Decrypt self-describing ciphertext and return plaintext.

        Verifies the ``<name>:`` prefix matches this backend.

        Raises:
            SecretBackendError: prefix mismatch OR decryption failed.
            SecretCorruptedError: ciphertext integrity check failed.
        """
        ...


@runtime_checkable
class SecretProvider(Protocol):
    """High-level secret access contract.

    Source: Configuration Architecture §7.3 + Blueprint §7.

    Backend selection opaque to consumers; SecretProvider probes backends
    in priority order at boot and selects the first available one. Required
    secrets fail-closed if no backend available.
    """

    def get(self, key: str, *, required: bool) -> SecretValue:
        """Retrieve secret ``key`` as a ``SecretValue`` (Pydantic ``SecretStr``).

        Args:
            key: Hierarchical dotted key (e.g. ``'auth.bearer_token'``).
            required: If True, missing secret raises ``SecretUnavailableError``.
                If False, missing secret returns an empty ``SecretValue('')``.

        Raises:
            SecretUnavailableError: ``required=True`` and secret missing.
            SecretCorruptedError: cache integrity check failed.
            PlaintextRequiredSecretError: secret is required + plaintext
                attempted (per Blueprint §3.6 + §7.6).
        """
        ...

    def set(self, key: str, value: SecretValue, *, required: bool) -> None:
        """Store ``value`` under ``key`` via the selected backend.

        Args:
            key: Hierarchical dotted key.
            value: Pydantic ``SecretStr`` wrapping the plaintext value.
            required: If True, plaintext PROHIBITED (rejects dev-mode override).

        Raises:
            SecretBackendError: storage failed.
            PlaintextRequiredSecretError: required=True + plaintext mode.
        """
        ...

    def rotate(self, key: str, *, required: bool) -> SecretValue:
        """Generate + store a new value for ``key``; return the new value.

        Per Blueprint §7.10 + §11.8:
        1. Generate new value (cryptographic random, 32+ bytes).
        2. Atomically replace via backend.
        3. Old value invalidated immediately (F-14 cache clear preserved
           via ``EventPublisher.publish(SETTINGS_CHANGED, ...)`` from caller).

        Returns:
            The new ``SecretValue`` (caller responsible for distributing).
        """
        ...

    def delete(self, key: str) -> None:
        """Remove ``key`` from the backend. No-op if not present."""
        ...

    def exists(self, key: str) -> bool:
        """Return True iff ``key`` is stored in the backend (without revealing value)."""
        ...
