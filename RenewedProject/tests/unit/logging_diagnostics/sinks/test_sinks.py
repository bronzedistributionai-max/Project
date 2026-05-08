"""Tests for ``logging_diagnostics.sinks``."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from logging_diagnostics.errors import SinkWriteError
from logging_diagnostics.records import LogLevel, LogRecord
from logging_diagnostics.sinks import (
    JsonlFileSink,
    RotatingFilePolicy,
    SinkRegistry,
)


def _make_record(message: str = '', payload: dict[str, object] | None = None) -> LogRecord:
    return LogRecord(
        timestamp='2026-05-07T12:00:00.000000+00:00',
        level=LogLevel.INFO,
        event='test',
        message=message,
        correlation_id=None,
        actor=None,
        actor_kind=None,
        scope='test',
        payload=payload or {},
    )


class TestRotatingFilePolicy:
    def test_size_trigger(self) -> None:
        policy = RotatingFilePolicy(max_bytes=100)
        policy.reset_for_new_file()
        assert policy.should_rotate(50) is False
        assert policy.should_rotate(100) is True
        assert policy.should_rotate(150) is True

    def test_time_trigger(self) -> None:
        from datetime import timedelta

        yesterday = date.today() - timedelta(days=1)
        policy = RotatingFilePolicy(max_bytes=100)
        policy.reset_for_new_file(today=yesterday)
        # File opened yesterday should trigger time rotation today.
        assert policy.should_rotate(0) is True

    def test_cooldown_blocks_rotation(self) -> None:
        policy = RotatingFilePolicy(max_bytes=100, cooldown_seconds=10.0)
        policy.reset_for_new_file()
        policy.trip_cooldown()
        assert policy.should_rotate(200) is False  # cooldown active
        assert policy.in_cooldown is True


class TestJsonlFileSink:
    def test_write_appends_newline(self, tmp_path: Path) -> None:
        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        sink.write(_make_record(message='one'))
        sink.write(_make_record(message='two'))
        sink.close()
        lines = (tmp_path / 'log.jsonl').read_text().splitlines()
        assert len(lines) == 2
        assert json.loads(lines[0])['message'] == 'one'
        assert json.loads(lines[1])['message'] == 'two'

    def test_parent_dir_missing_raises(self, tmp_path: Path) -> None:
        with pytest.raises(SinkWriteError):
            JsonlFileSink(tmp_path / 'missing' / 'log.jsonl')

    def test_close_is_idempotent(self, tmp_path: Path) -> None:
        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        sink.close()
        sink.close()  # second call does not raise

    def test_write_after_close_raises(self, tmp_path: Path) -> None:
        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        sink.close()
        with pytest.raises(SinkWriteError):
            sink.write(_make_record())

    def test_rotation_creates_renamed_file(self, tmp_path: Path) -> None:
        # Trigger rotation via tiny max_bytes.
        policy = RotatingFilePolicy(max_bytes=10)
        sink = JsonlFileSink(tmp_path / 'log.jsonl', policy=policy)
        sink.write(_make_record(message='first record padded'))
        sink.write(_make_record(message='triggers rotation'))
        sink.close()
        # Original log.jsonl exists + at least one rotated file.
        files = sorted(p.name for p in tmp_path.iterdir())
        assert 'log.jsonl' in files
        assert any(name != 'log.jsonl' and name.startswith('log.jsonl') for name in files)


class TestSinkRegistry:
    def test_attach_dispatches_to_all(self, tmp_path: Path) -> None:
        a = JsonlFileSink(tmp_path / 'a.jsonl')
        b = JsonlFileSink(tmp_path / 'b.jsonl')
        registry = SinkRegistry([a, b])
        registry.write_all(_make_record(message='hi'))
        registry.flush_all()
        registry.close_all()
        assert 'hi' in (tmp_path / 'a.jsonl').read_text()
        assert 'hi' in (tmp_path / 'b.jsonl').read_text()

    def test_per_sink_failure_isolated(self, tmp_path: Path) -> None:
        good = JsonlFileSink(tmp_path / 'good.jsonl')

        class _BadSink:
            name = 'bad'

            def write(self, record: LogRecord) -> None:
                raise RuntimeError('boom')

            def flush(self) -> None: ...
            def close(self) -> None: ...

        bad = _BadSink()
        registry = SinkRegistry([good, bad])
        registry.write_all(_make_record(message='hello'))
        # Good sink got the record despite bad sink failing.
        assert 'hello' in (tmp_path / 'good.jsonl').read_text()
        # Failure counter incremented.
        counts = registry.failure_counts()
        assert counts.get('bad', 0) == 1
