"""``ConfigProvider`` — top-level facade composing Registry + stores +
secrets + identity → typed views.

Per Configuration Architecture §7.1 + Phase 2 02_decisions_log.md D-17.

Lifecycle Phase 9 constructs ``DefaultConfigProvider`` once at boot and
threads typed views into consumer layers.
"""

from __future__ import annotations

from configuration.provider.config_provider import (
    ConfigProvider,
    DefaultConfigProvider,
    register_configuration_events,
)

__all__ = [
    'ConfigProvider',
    'DefaultConfigProvider',
    'register_configuration_events',
]
