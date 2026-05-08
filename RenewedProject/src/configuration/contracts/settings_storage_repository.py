"""Step 8 — ``SettingsStorageRepository`` Protocol.

Per Configuration Blueprint §6.2 + Architecture §5 entry 3 + Manifest §4.5.

Phase 2 declares the Protocol. The concrete (PostgreSQL key-value table
+ generation counter + post-commit hook) lives in Phase 4 (Database).
Configuration consumes the Protocol via injection — Manifest §4.5 split:
Configuration owns Registry; Database owns storage adapter.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class SettingsStorageEntry:
    """A single shared-settings entry.

    Source: Configuration Architecture §16.3 (generation counter) +
    Database future §7.4 (storage adapter columns).
    """

    key: str
    value: object  # JSON-serializable; type validated by Registry on write
    generation: int
    updated_at: str  # ISO 8601 UTC


@runtime_checkable
class SettingsStorageRepository(Protocol):
    """Database-backed key-value storage for shared settings.

    Source: Configuration Blueprint §6.2 + Database §7.4 + Manifest §4.5.

    Database Phase 4 implements this Protocol (PostgreSQL ``app_settings``
    table). Configuration Phase 2 consumes via injection — never direct
    table access.

    Generation counter (per Architecture §16.3):
    - Each row carries a ``generation`` column.
    - ``set(...)`` does atomic
      ``UPDATE app_settings SET value = ?, generation = generation + 1
      WHERE key = ? RETURNING generation``.
    - Caller stores generation snapshot for stale-detection.

    Post-commit hook (per Architecture §16.4):
    - Implementations fire synchronous post-commit hook (per
      Database §7.4 ``register_post_commit_hook``).
    - Configuration cache subscribers receive notification.
    """

    def get(self, key: str) -> SettingsStorageEntry | None:
        """Return the entry for ``key``, or ``None`` if missing."""
        ...

    def set(self, key: str, value: object) -> SettingsStorageEntry:
        """Atomically set ``value`` under ``key``; return updated entry.

        Validates ``key`` against ``SettingsDefinitionRegistry`` (per Blueprint
        §5.6 + §6.2). Raises ``UndefinedSettingError`` / ``OutOfRangeError`` /
        ``WrongTypeError`` / ``WrongStorageError`` per Registry validation.
        """
        ...

    def delete(self, key: str) -> bool:
        """Remove ``key``. Returns True iff a row was deleted."""
        ...

    def all(self) -> Iterator[SettingsStorageEntry]:
        """Iterate all entries (snapshot — does not block writers)."""
        ...

    def get_generation(self, key: str) -> int:
        """Return the current generation counter for ``key``.

        Used by cache layer for stale-detection without fetching the value.
        """
        ...
