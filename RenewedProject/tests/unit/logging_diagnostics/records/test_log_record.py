"""Tests for ``logging_diagnostics.records`` — LogRecord + JSONL serializer."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from logging_diagnostics.records import (
    LogLevel,
    LogRecord,
    deserialize_record,
    serialize_record,
)


class TestLogLevel:
    def test_levels_match_stdlib_integers(self) -> None:
        assert LogLevel.TRACE.value == 5
        assert LogLevel.DEBUG.value == 10
        assert LogLevel.INFO.value == 20
        assert LogLevel.WARNING.value == 30
        assert LogLevel.ERROR.value == 40
        assert LogLevel.CRITICAL.value == 50

    def test_label_returns_uppercase_name(self) -> None:
        assert LogLevel.INFO.label == 'INFO'
        assert LogLevel.WARNING.label == 'WARNING'

    def test_ordering_via_intenum(self) -> None:
        assert LogLevel.DEBUG < LogLevel.INFO
        assert LogLevel.ERROR > LogLevel.WARNING


class TestLogRecord:
    def test_construct_minimal(self) -> None:
        rec = LogRecord(
            timestamp='2026-05-07T12:00:00.000000+00:00',
            level=LogLevel.INFO,
            event='test',
            message='hello',
            correlation_id=None,
            actor=None,
            actor_kind=None,
            scope='test',
        )
        assert rec.event == 'test'
        assert rec.payload == {}
        assert rec.extra == {}

    def test_frozen_dataclass(self) -> None:
        rec = LogRecord(
            timestamp='2026-05-07T12:00:00.000000+00:00',
            level=LogLevel.INFO,
            event='test',
            message='',
            correlation_id=None,
            actor=None,
            actor_kind=None,
            scope='x',
        )
        with pytest.raises(Exception):
            rec.event = 'mutated'  # type: ignore[misc]

    def test_utcnow_iso_format(self) -> None:
        ts = LogRecord.utcnow_iso()
        # Round-trip parse to verify ISO-8601 format with microseconds.
        parsed = datetime.fromisoformat(ts)
        assert parsed.tzinfo is not None


class TestSerialization:
    def test_round_trip_preserves_fields(self) -> None:
        rec = LogRecord(
            timestamp='2026-05-07T12:00:00.000000+00:00',
            level=LogLevel.WARNING,
            event='x.y',
            message='hello',
            correlation_id='abc123',
            actor='alice',
            actor_kind='USER',
            scope='database',
            payload={'count': 7, 'nested': {'a': 1}},
            stage='boot',
            source='module.function',
            extra={'tag': 'unit-test'},
        )
        line = serialize_record(rec)
        parsed = deserialize_record(line)
        assert parsed['event'] == 'x.y'
        assert parsed['level'] == 'WARNING'
        assert parsed['payload']['count'] == 7
        assert parsed['payload']['nested']['a'] == 1

    def test_serialization_is_deterministic(self) -> None:
        rec = LogRecord(
            timestamp='2026-05-07T12:00:00.000000+00:00',
            level=LogLevel.INFO,
            event='x',
            message='',
            correlation_id=None,
            actor=None,
            actor_kind=None,
            scope='s',
            payload={'b': 1, 'a': 2},
        )
        line = serialize_record(rec)
        # sort_keys=True so 'a' comes before 'b'.
        assert line.index('"a":2') < line.index('"b":1')

    def test_serialization_no_trailing_newline(self) -> None:
        rec = LogRecord(
            timestamp='2026-05-07T12:00:00.000000+00:00',
            level=LogLevel.INFO,
            event='x',
            message='',
            correlation_id=None,
            actor=None,
            actor_kind=None,
            scope='s',
        )
        line = serialize_record(rec)
        assert not line.endswith('\n')

    def test_path_serialization(self) -> None:
        rec = LogRecord(
            timestamp='2026-05-07T12:00:00.000000+00:00',
            level=LogLevel.INFO,
            event='x',
            message='',
            correlation_id=None,
            actor=None,
            actor_kind=None,
            scope='s',
            payload={'path': Path('/tmp/x')},
        )
        line = serialize_record(rec)
        parsed = json.loads(line)
        assert isinstance(parsed['payload']['path'], str)

    def test_secret_str_redacted_in_serialization(self) -> None:
        # SecretStr defense-in-depth should never leak into JSON output.
        from pydantic import SecretStr

        rec = LogRecord(
            timestamp='2026-05-07T12:00:00.000000+00:00',
            level=LogLevel.INFO,
            event='x',
            message='',
            correlation_id=None,
            actor=None,
            actor_kind=None,
            scope='s',
            payload={'secret': SecretStr('hunter2')},
        )
        line = serialize_record(rec)
        assert 'hunter2' not in line
        assert '<redacted>' in line
