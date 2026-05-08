"""Deterministic JSONL serializer for ``LogRecord``.

Uses stdlib ``json`` (D-16: NO ujson/orjson dependency). Provides a
``default=`` callback that handles common non-JSON-native types:
- ``datetime`` → ISO-8601 string.
- ``Path`` → str (NOTE: paths must already be redacted by Layer 2 of
  Redactor before reaching this serializer; serializer does not redact).
- ``Enum`` → ``.value`` (or ``.name`` for IntEnum).
- ``bytes`` → ``base64.b64encode().decode('ascii')``.
- ``set`` / ``frozenset`` → sorted ``list``.
- Pydantic ``SecretStr`` (if present) → ``'<redacted>'`` (defense-in-depth).
- Any other unknown type → ``repr()`` (last-resort).
"""

from __future__ import annotations

import base64
import enum
import json
from dataclasses import asdict
from datetime import date, datetime
from pathlib import PurePath
from typing import Any

from logging_diagnostics.records.log_record import LogRecord


def _default(obj: Any) -> Any:
    """JSON encoder fallback for non-native types."""
    if isinstance(obj, datetime | date):
        return obj.isoformat()
    if isinstance(obj, PurePath):
        return str(obj)
    if isinstance(obj, enum.IntEnum):
        # IntEnum is a subclass of int; prefer name for readability.
        return obj.name
    if isinstance(obj, enum.Enum):
        return obj.value
    if isinstance(obj, bytes | bytearray):
        return base64.b64encode(bytes(obj)).decode('ascii')
    if isinstance(obj, set | frozenset):
        return sorted(obj, key=repr)
    # Pydantic SecretStr defense-in-depth.
    classname = type(obj).__name__
    if classname in {'SecretStr', 'SecretBytes'}:
        return '<redacted>'
    # Last-resort: stringify.
    return repr(obj)


def serialize_record(record: LogRecord) -> str:
    """Serialize a ``LogRecord`` to a single JSONL line (no trailing newline).

    Output is UTF-8, sort_keys=True (deterministic ordering),
    separators=(',', ':') (compact).

    Args:
        record: The LogRecord to serialize.

    Returns:
        Single-line JSON string, suitable for ``f.write(line + '\\n')``.
    """
    payload = asdict(record)
    # Convert IntEnum level to its name explicitly (asdict preserves the
    # enum which the default callback would also handle; explicit is clearer).
    payload['level'] = record.level.name
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
        default=_default,
    )


def deserialize_record(line: str) -> dict[str, Any]:
    """Parse a JSONL line back to a ``dict`` (round-trip helper for tests).

    Returns a plain ``dict`` (NOT a ``LogRecord`` — tests assert on the
    JSON shape, not the dataclass identity). The Phase 3 acceptance
    criterion §6.1 «Structured logs JSONL serialization round-trip» is
    satisfied by ``json.loads(serialize_record(r)) == asdict(r)`` modulo
    the level-as-string transformation.
    """
    parsed: dict[str, Any] = json.loads(line)
    return parsed


__all__ = ['serialize_record', 'deserialize_record']
