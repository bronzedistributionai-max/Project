"""``EntropyManager`` — F-004 entropy lock + F-27 per-install entropy + F-027 cache integrity.

Per Configuration Blueprint §7.7-§7.8.

CRITICAL invariants:
- F-004 entropy lock — read + create-if-missing under single ``threading.RLock()``.
  DO NOT loosen — preserves Batch 11 audit fix.
- F-27 per-install entropy 32-byte file at
  ``%LOCALAPPDATA%\\TrademarkMonitor\\.secret_entropy.bin``.
- F-027 SHA-256 cache integrity check on every access.
"""

from __future__ import annotations

import logging
import os
import secrets
import threading
from pathlib import Path

from configuration.errors import StorageUnavailableError
from configuration.secrets.cache_integrity import (
    cache_integrity_digest,
    verify_cache_integrity,
)

_LOGGER = logging.getLogger('configuration.secrets.entropy')

ENTROPY_SIZE_BYTES: int = 32
"""F-27 invariant — per-install entropy = 32 bytes (256 bits)."""

DEFAULT_ENTROPY_FILENAME: str = '.secret_entropy.bin'


def default_entropy_path() -> Path:
    """Return the canonical entropy file path.

    Per Blueprint §7.7: ``%LOCALAPPDATA%\\TrademarkMonitor\\.secret_entropy.bin``
    on Windows; cross-platform fallback under ``~/.config/TrademarkMonitor/``.
    """
    localappdata = os.environ.get('LOCALAPPDATA')
    if localappdata:
        return Path(localappdata) / 'TrademarkMonitor' / DEFAULT_ENTROPY_FILENAME
    return Path.home() / '.config' / 'TrademarkMonitor' / DEFAULT_ENTROPY_FILENAME


class EntropyManager:
    """F-004 entropy lock + F-27 per-install entropy + F-027 cache integrity.

    Thread-safe (single ``RLock`` guards all entropy operations).

    Source: Configuration Blueprint §7.7-§7.8.
    """

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._lock = threading.RLock()
        self._cached_entropy: bytes | None = None
        self._cached_digest: bytes | None = None
        # Ensure parent dir exists.
        self._path.parent.mkdir(parents=True, exist_ok=True)

    @property
    def path(self) -> Path:
        return self._path

    def get_entropy(self) -> bytes:
        """Return the per-install entropy (32 bytes), creating if missing.

        F-004 invariant — read + create-if-missing under single lock.
        F-027 invariant — SHA-256 cache integrity verified on every access.

        Raises:
            SecretCorruptedError: cache integrity check failed.
            StorageUnavailableError: file system error.
        """
        with self._lock:
            if self._cached_entropy is not None and self._cached_digest is not None:
                # F-027 — verify cached entropy hasn't been tampered with.
                verify_cache_integrity(self._cached_entropy, self._cached_digest)
                return self._cached_entropy

            entropy = self._read_or_create_entropy_file()
            self._cached_entropy = entropy
            self._cached_digest = cache_integrity_digest(entropy)
            return entropy

    def _read_or_create_entropy_file(self) -> bytes:
        """Read existing entropy file OR create a new 32-byte one.

        Lock MUST be held by the caller (F-004).
        """
        if self._path.exists():
            try:
                data = self._path.read_bytes()
            except OSError as exc:
                raise StorageUnavailableError(
                    f'cannot read entropy file at {self._path}: {exc}'
                ) from exc
            if len(data) != ENTROPY_SIZE_BYTES:
                # File exists but wrong size — treat as corruption (do NOT
                # silently regenerate; require operator intervention).
                raise StorageUnavailableError(
                    f'entropy file at {self._path} has wrong size '
                    f'({len(data)} != {ENTROPY_SIZE_BYTES}); manual recovery required'
                )
            return data

        # First boot: generate new entropy.
        entropy = secrets.token_bytes(ENTROPY_SIZE_BYTES)
        self._write_entropy_file(entropy)
        _LOGGER.info(
            'per-install entropy file created at %s (%d bytes)',
            self._path,
            ENTROPY_SIZE_BYTES,
        )
        return entropy

    def _write_entropy_file(self, entropy: bytes) -> None:
        """Atomically write the entropy file (tmp + os.replace).

        Lock MUST be held by the caller. Sets restrictive permissions
        (user read/write only) where supported.
        """
        if len(entropy) != ENTROPY_SIZE_BYTES:
            raise ValueError(
                f'entropy must be exactly {ENTROPY_SIZE_BYTES} bytes; got {len(entropy)}'
            )
        tmp_path = self._path.with_suffix(self._path.suffix + '.tmp')
        try:
            # 0o600 = user read/write only (best-effort on Windows).
            fd = os.open(
                str(tmp_path),
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_TRUNC,
                0o600,
            )
            with os.fdopen(fd, 'wb') as fout:
                fout.write(entropy)
                fout.flush()
                os.fsync(fout.fileno())
            os.replace(tmp_path, self._path)
        except OSError as exc:
            # Cleanup tmp on failure.
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise StorageUnavailableError(
                f'cannot write entropy file to {self._path}: {exc}'
            ) from exc

    def reset_cache(self) -> None:
        """Drop the cached entropy. Next ``get_entropy()`` re-reads from disk.

        For test isolation. Production code MUST NOT call this.
        """
        with self._lock:
            self._cached_entropy = None
            self._cached_digest = None
