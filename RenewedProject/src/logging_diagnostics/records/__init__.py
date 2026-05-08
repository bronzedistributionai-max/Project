"""``records/`` — LogRecord schema + LogLevel enum + JSONL serializer.

Per Logging Blueprint §8 (LogRecord) + §7 (LogLevel) + Phase 3 D-02 (frozen
dataclass) + D-16 (stdlib json — no ujson/orjson dependency).
"""

from __future__ import annotations

from logging_diagnostics.records.json_serializer import (
    deserialize_record,
    serialize_record,
)
from logging_diagnostics.records.log_level import LogLevel
from logging_diagnostics.records.log_record import LogRecord

__all__ = [
    'LogLevel',
    'LogRecord',
    'deserialize_record',
    'serialize_record',
]
