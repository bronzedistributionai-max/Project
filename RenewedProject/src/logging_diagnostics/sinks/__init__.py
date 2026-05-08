"""``sinks/`` — Sink Protocol + concrete sinks + composite registry.

Per Logging Blueprint §6 + Phase 3 D-15 (LOG-01 cooldown).
"""

from __future__ import annotations

from logging_diagnostics.sinks.jsonl_file_sink import JsonlFileSink
from logging_diagnostics.sinks.rotating_file_policy import RotatingFilePolicy
from logging_diagnostics.sinks.sink_protocol import Sink
from logging_diagnostics.sinks.sink_registry import SinkRegistry

__all__ = [
    'JsonlFileSink',
    'RotatingFilePolicy',
    'Sink',
    'SinkRegistry',
]
