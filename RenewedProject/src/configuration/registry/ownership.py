"""``Ownership`` enum — declares which storage backend a setting uses.

Per Configuration Architecture §6.2 + Blueprint §5.1 + §6.4 (storage router).

Routing happens at ``ConfigWriteAPI.set(key, value)``:
- ``LOCAL`` → ``LocalMachineConfigStore`` (JSON file).
- ``SHARED`` → ``SettingsStorageRepository`` (Database — Phase 4).
- ``SECRET`` → ``SecretProvider`` (DPAPI / Fernet).
"""

from __future__ import annotations

from enum import StrEnum


class Ownership(StrEnum):
    """Closed-list of storage backend ownership.

    Source: Configuration Architecture §6.2 + Blueprint §5.1.
    """

    LOCAL = 'local'
    """Per-machine local file (JSON)."""

    SHARED = 'shared'
    """Shared via Database storage adapter (per Manifest §4.5 split)."""

    SECRET = 'secret'
    """OS credential store (DPAPI Windows) OR encrypted file (Fernet)
    fallback. Plaintext PROHIBITED for required secrets per Blueprint §3.6.
    """
