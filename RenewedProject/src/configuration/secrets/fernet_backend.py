"""``FernetBackend`` — cross-platform encrypted file backend.

Per Configuration Blueprint §7.5.

Algorithm: Fernet (AES-128-CBC + HMAC-SHA256) + scrypt KDF.
Per-install entropy used as scrypt salt (F-27 invariant preserved).

scrypt parameters per current Tier 2 (preserved verbatim):
- N = 2^14 (16384)
- r = 8
- p = 1
- dklen = 32

Self-describing prefix: ``b'fernet:'`` per §7.5.
"""

from __future__ import annotations

import base64
import logging

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from configuration.errors import SecretBackendError, SecretCorruptedError
from configuration.secrets.entropy import EntropyManager

_LOGGER = logging.getLogger('configuration.secrets.fernet_backend')

# Self-describing prefix per Blueprint §7.5.
PREFIX = b'fernet:'

# scrypt parameters per Blueprint §7.5 (current Tier 2 preserved).
_SCRYPT_N = 2**14  # 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32

# Fernet keys are URL-safe base64-encoded 32-byte values.
_FERNET_KEY_LEN = 32


class FernetBackend:
    """Cross-platform Fernet (AES-128-CBC + HMAC-SHA256) backend.

    Source: Configuration Blueprint §7.5.
    """

    name = 'fernet'
    """Self-describing prefix per Protocol contract."""

    def __init__(self, entropy_manager: EntropyManager) -> None:
        self._entropy_manager = entropy_manager
        self._cached_fernet: Fernet | None = None

    def is_available(self) -> bool:
        """Always True — Fernet works on any platform with cryptography library.

        Source: Configuration Blueprint §7.3 priority ordering.
        """
        return True

    def encrypt(self, plaintext: bytes) -> bytes:
        """Encrypt ``plaintext`` with Fernet; return ``b'fernet:' + token``.

        Source: Configuration Blueprint §7.5.
        """
        if not isinstance(plaintext, bytes):
            raise SecretBackendError(f'plaintext must be bytes; got {type(plaintext).__name__}')
        try:
            fernet = self._get_fernet()
            token: bytes = fernet.encrypt(plaintext)
        except Exception as exc:
            raise SecretBackendError(f'Fernet encryption failed: {exc}') from exc
        return PREFIX + bytes(token)

    def decrypt(self, ciphertext: bytes) -> bytes:
        """Decrypt ``b'fernet:' + token`` → plaintext bytes.

        Raises:
            SecretBackendError: prefix mismatch.
            SecretCorruptedError: Fernet token integrity check failed
                (HMAC-SHA256 verification fails).
        """
        if not isinstance(ciphertext, bytes):
            raise SecretBackendError(f'ciphertext must be bytes; got {type(ciphertext).__name__}')
        if not ciphertext.startswith(PREFIX):
            raise SecretBackendError(f'ciphertext does not have FernetBackend prefix {PREFIX!r}')
        token = ciphertext[len(PREFIX) :]
        try:
            fernet = self._get_fernet()
            decrypted: bytes = fernet.decrypt(token)
            return bytes(decrypted)
        except InvalidToken as exc:
            # Fernet's InvalidToken means HMAC mismatch OR malformed token.
            raise SecretCorruptedError(
                f'Fernet token integrity check failed (HMAC-SHA256 mismatch): {exc}'
            ) from exc
        except Exception as exc:
            raise SecretBackendError(f'Fernet decryption failed: {exc}') from exc

    def _get_fernet(self) -> Fernet:
        """Return the cached ``Fernet`` instance, deriving the key on first use.

        The Fernet key is derived deterministically from the per-install
        entropy via scrypt KDF (F-27 invariant). Caching avoids re-running
        scrypt on every secret access.
        """
        if self._cached_fernet is not None:
            return self._cached_fernet
        entropy = self._entropy_manager.get_entropy()
        # scrypt KDF: derive 32-byte key material from entropy.
        # The salt is the entropy itself per §7.5 (per-install entropy used
        # as scrypt salt). For first-impl we use a fixed application-context
        # salt prefix concatenated with entropy; this preserves the
        # current-code pattern where entropy seeds the KDF.
        kdf = Scrypt(
            salt=entropy,
            length=_FERNET_KEY_LEN,
            n=_SCRYPT_N,
            r=_SCRYPT_R,
            p=_SCRYPT_P,
        )
        # Derive from a fixed application context label (not the secret itself);
        # the per-install entropy salts the derivation so different installs
        # produce different keys.
        derived = kdf.derive(b'trademark-monitor.fernet-backend')
        # Fernet expects URL-safe base64-encoded 32-byte key.
        fernet_key = base64.urlsafe_b64encode(derived)
        self._cached_fernet = Fernet(fernet_key)
        _LOGGER.debug('FernetBackend Fernet key derived via scrypt KDF')
        return self._cached_fernet
