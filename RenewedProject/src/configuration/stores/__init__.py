"""Storage backends for Configuration: ``LocalMachineConfigStore`` + router.

Per Configuration Blueprint §6 (Config Storage Blueprint).
"""

from __future__ import annotations

from configuration.stores.local_machine_config_store import (
    LocalMachineConfigStore,
    default_local_config_path,
)

__all__ = [
    'LocalMachineConfigStore',
    'default_local_config_path',
]
