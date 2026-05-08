"""``GenerationCounter`` — atomic monotonically-increasing counter per storage.

Per Configuration Architecture §16.3 + Blueprint §16.3.

Each storage backend (LocalMachineConfigStore, SettingsStorageRepository,
SecretProvider) maintains its own counter. Consumers cache the snapshot
generation; on next read, comparison detects stale cache (M-01 pattern
preserved per Architecture §2.11).
"""

from __future__ import annotations

import threading


class GenerationCounter:
    """Thread-safe monotonically-increasing counter.

    Source: Configuration Architecture §16.3.
    """

    def __init__(self, initial: int = 0) -> None:
        if initial < 0:
            raise ValueError(f'initial must be >= 0; got {initial}')
        self._lock = threading.Lock()
        self._value = initial

    def current(self) -> int:
        """Return the current generation (snapshot)."""
        with self._lock:
            return self._value

    def increment(self) -> int:
        """Atomically increment and return the new generation."""
        with self._lock:
            self._value += 1
            return self._value

    def reset(self, value: int = 0) -> None:
        """Reset to ``value`` (for tests).

        Production code should NEVER call this — counters are monotonically
        non-decreasing across the process lifetime.
        """
        if value < 0:
            raise ValueError(f'value must be >= 0; got {value}')
        with self._lock:
            self._value = value
