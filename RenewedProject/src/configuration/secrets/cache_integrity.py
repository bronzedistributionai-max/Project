"""F-027 SHA-256 cache integrity check.

Per Configuration Blueprint §7.8.

Used by ``EntropyManager`` to verify cached entropy hasn't been tampered
with between accesses. Mismatch raises ``SecretCorruptedError`` and
triggers boot abort.
"""

from __future__ import annotations

import hashlib

from configuration.errors import SecretCorruptedError


def cache_integrity_digest(value: bytes) -> bytes:
    """Compute the SHA-256 digest of ``value`` per F-027."""
    return hashlib.sha256(value).digest()


def verify_cache_integrity(value: bytes, expected_digest: bytes) -> None:
    """Verify ``value``'s SHA-256 digest equals ``expected_digest``.

    Raises:
        SecretCorruptedError: digest mismatch (cached entropy tampered or
            corrupted in memory).
    """
    actual = cache_integrity_digest(value)
    # Constant-time comparison to thwart timing attacks (defense-in-depth).
    if not _constant_time_equal(actual, expected_digest):
        raise SecretCorruptedError(
            'F-027 cache integrity check failed — cached secret material '
            'tampered or corrupted in memory'
        )


def _constant_time_equal(a: bytes, b: bytes) -> bool:
    """Constant-time byte comparison."""
    if len(a) != len(b):
        return False
    diff = 0
    for x, y in zip(a, b, strict=True):
        diff |= x ^ y
    return diff == 0
