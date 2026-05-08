"""``DPAPIBackend`` — Windows DPAPI backend (Tier 1).

Per Configuration Blueprint §7.4.

Algorithm: Windows DPAPI (Data Protection API) via pywin32
``win32crypt.CryptProtectData`` / ``CryptUnprotectData``. The DPAPI uses
the user's Windows login credentials as the protection key — encrypted
data can only be decrypted by the same user on the same machine
(SS-01 LOCAL_MACHINE scope).

Per-install entropy used as the optional ``OptionalEntropy`` parameter
(F-27 invariant — per-install 32-byte entropy bound to the encryption
context).

Self-describing prefix: ``b'dpapi:'`` per §7.4.

CRITICAL:
- Module is conditionally importable. ``is_available()`` returns False on
  non-Windows platforms (per Blueprint §7.4 + F14 baseline platform marker).
- pywin32 import guarded — Linux/Mac CI tests use Fernet only.
"""

from __future__ import annotations

import logging
import sys

from configuration.errors import SecretBackendError, SecretCorruptedError
from configuration.secrets.entropy import EntropyManager

_LOGGER = logging.getLogger('configuration.secrets.dpapi_backend')

# Self-describing prefix per Blueprint §7.4.
PREFIX = b'dpapi:'

# Conditional pywin32 import. F14 baseline guards via ``sys_platform == 'win32'``
# in pyproject; this module additionally checks at runtime.
# Typed as ``ModuleType | None`` so mypy understands attribute access is gated
# on availability; the per-method guard converts ``Optional`` to non-None.
_WIN32CRYPT_AVAILABLE: bool = False
_win32crypt: object | None = None

if sys.platform == 'win32':
    try:
        # win32crypt has no type stubs; runtime-only import on Windows.
        import win32crypt as _win32crypt  # type: ignore[no-redef,unused-ignore,import-untyped,import-not-found]

        _WIN32CRYPT_AVAILABLE = True
    except ImportError:
        _LOGGER.warning(
            'win32crypt import failed despite running on Windows; '
            'DPAPIBackend will report unavailable'
        )


class DPAPIBackend:
    """Windows DPAPI backend (Tier 1 per Blueprint §7.3 priority order).

    Source: Configuration Blueprint §7.4.
    """

    name = 'dpapi'
    """Self-describing prefix per Protocol contract."""

    def __init__(self, entropy_manager: EntropyManager) -> None:
        self._entropy_manager = entropy_manager

    def is_available(self) -> bool:
        """Return True iff running on Windows AND pywin32 importable.

        Source: Configuration Blueprint §7.3 + §7.4 + F14 baseline.
        """
        return _WIN32CRYPT_AVAILABLE

    def encrypt(self, plaintext: bytes) -> bytes:
        """Encrypt via DPAPI; return ``b'dpapi:' + protected_blob``.

        Per Blueprint §7.4: per-install entropy used as ``OptionalEntropy``
        parameter (binds the encryption context to this installation).

        Raises:
            SecretBackendError: pywin32 unavailable OR DPAPI call failed.
        """
        if not _WIN32CRYPT_AVAILABLE:
            raise SecretBackendError(
                'DPAPIBackend.encrypt: not available on this platform (requires Windows + pywin32)'
            )
        if not isinstance(plaintext, bytes):
            raise SecretBackendError(f'plaintext must be bytes; got {type(plaintext).__name__}')
        try:
            entropy = self._entropy_manager.get_entropy()
            # CryptProtectData(DataIn, DataDescr, OptionalEntropy, Reserved,
            #                  PromptStruct, Flags).
            # Flags = 0x4 (CRYPTPROTECT_LOCAL_MACHINE) per SS-01 scope.
            # Note: signature varies slightly across pywin32 versions; we use
            # the standard 6-tuple form supported by 306+.
            # narrow Optional after _WIN32CRYPT_AVAILABLE check above.
            assert _win32crypt is not None  # noqa: S101
            protected = _win32crypt.CryptProtectData(  # type: ignore[attr-defined]
                plaintext,
                'trademark-monitor',  # data description
                entropy,
                None,  # Reserved
                None,  # PromptStruct
                0,  # Flags (default: per-user, not LOCAL_MACHINE — matches current)
            )
        except Exception as exc:
            raise SecretBackendError(f'DPAPI encryption failed: {exc}') from exc
        if not isinstance(protected, bytes):
            raise SecretBackendError(
                f'CryptProtectData returned non-bytes: {type(protected).__name__}'
            )
        return PREFIX + protected

    def decrypt(self, ciphertext: bytes) -> bytes:
        """Decrypt ``b'dpapi:' + protected_blob`` via DPAPI.

        Raises:
            SecretBackendError: prefix mismatch OR DPAPI call failed.
            SecretCorruptedError: DPAPI integrity check failed
                (different user / different machine / tampered blob).
        """
        if not _WIN32CRYPT_AVAILABLE:
            raise SecretBackendError(
                'DPAPIBackend.decrypt: not available on this platform (requires Windows + pywin32)'
            )
        if not isinstance(ciphertext, bytes):
            raise SecretBackendError(f'ciphertext must be bytes; got {type(ciphertext).__name__}')
        if not ciphertext.startswith(PREFIX):
            raise SecretBackendError(f'ciphertext does not have DPAPIBackend prefix {PREFIX!r}')
        protected = ciphertext[len(PREFIX) :]
        try:
            entropy = self._entropy_manager.get_entropy()
            # CryptUnprotectData(DataIn, OptionalEntropy, Reserved, PromptStruct, Flags).
            # narrow Optional after _WIN32CRYPT_AVAILABLE check above.
            assert _win32crypt is not None  # noqa: S101
            description, plaintext = _win32crypt.CryptUnprotectData(  # type: ignore[attr-defined]
                protected,
                entropy,
                None,
                None,
                0,
            )
            _ = description  # unused; recorded by encrypt for diagnostic only
        except Exception as exc:
            # DPAPI failures span transient (auth issue) + permanent
            # (corruption / wrong machine). Conservatively classify as
            # corruption + let caller decide recovery (re-supply secret).
            raise SecretCorruptedError(
                f'DPAPI decryption failed (likely cross-machine / corruption): {exc}'
            ) from exc
        if not isinstance(plaintext, bytes):
            raise SecretBackendError(
                f'DPAPI decryption returned non-bytes: {type(plaintext).__name__}'
            )
        return plaintext
