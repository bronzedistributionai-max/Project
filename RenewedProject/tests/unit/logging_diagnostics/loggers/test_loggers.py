"""Tests for ``logging_diagnostics.loggers``."""

from __future__ import annotations

import json
from pathlib import Path

from logging_diagnostics.loggers import LoggerFactory, StructuredLogger
from logging_diagnostics.records import LogLevel
from logging_diagnostics.redaction import create_redactor
from logging_diagnostics.sinks import JsonlFileSink, SinkRegistry


def _read_records(p: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in p.read_text().splitlines() if line]


class TestStructuredLogger:
    def test_emit_writes_record(self, tmp_path: Path) -> None:
        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        registry = SinkRegistry([sink])
        logger = StructuredLogger('test', create_redactor(), registry)
        logger.info('test.event', 'hello')
        sink.close()
        records = _read_records(tmp_path / 'log.jsonl')
        assert len(records) == 1
        assert records[0]['event'] == 'test.event'
        assert records[0]['level'] == 'INFO'
        assert records[0]['scope'] == 'test'

    def test_redactor_applied_to_message(self, tmp_path: Path) -> None:
        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        registry = SinkRegistry([sink])
        logger = StructuredLogger('test', create_redactor(), registry)
        logger.warning('test', 'password=hunter2')
        sink.close()
        content = (tmp_path / 'log.jsonl').read_text()
        assert 'hunter2' not in content
        assert '<redacted>' in content

    def test_redactor_applied_to_payload(self, tmp_path: Path) -> None:
        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        registry = SinkRegistry([sink])
        logger = StructuredLogger('test', create_redactor(), registry)
        logger.info('test', '', token='secret-abc-12345')
        sink.close()
        content = (tmp_path / 'log.jsonl').read_text()
        assert 'secret-abc-12345' not in content

    def test_emit_with_explicit_extra_and_source(self, tmp_path: Path) -> None:
        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        registry = SinkRegistry([sink])
        logger = StructuredLogger('test', create_redactor(), registry)
        logger.emit(
            LogLevel.ERROR,
            'test',
            'failure',
            payload={'count': 3},
            extra={'tag': 'x'},
            source='module:1',
        )
        sink.close()
        records = _read_records(tmp_path / 'log.jsonl')
        first = records[0]
        extra = first['extra']
        payload_dict = first['payload']
        assert isinstance(extra, dict)
        assert isinstance(payload_dict, dict)
        assert extra['tag'] == 'x'
        assert payload_dict['count'] == 3
        assert first['source'] == 'module:1'

    def test_correlation_resolver_applied(self, tmp_path: Path) -> None:
        from logging_diagnostics.correlation import CorrelationSnapshot

        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        registry = SinkRegistry([sink])
        logger = StructuredLogger(
            'test',
            create_redactor(),
            registry,
            correlation_resolver=lambda: CorrelationSnapshot(
                correlation_id='abc123',
                request_id=None,
                job_id=None,
                user_hash=None,
                scope=None,
            ),
        )
        logger.info('x', 'y')
        sink.close()
        records = _read_records(tmp_path / 'log.jsonl')
        assert records[0]['correlation_id'] == 'abc123'

    def test_actor_resolver_applied(self, tmp_path: Path) -> None:
        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        registry = SinkRegistry([sink])
        logger = StructuredLogger(
            'test',
            create_redactor(),
            registry,
            actor_resolver=lambda: ('alice@host', 'USER'),
        )
        logger.info('x', 'y')
        sink.close()
        records = _read_records(tmp_path / 'log.jsonl')
        assert records[0]['actor'] == 'alice@host'
        assert records[0]['actor_kind'] == 'USER'


class TestLoggerFactory:
    def test_get_caches_by_scope(self, tmp_path: Path) -> None:
        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        registry = SinkRegistry([sink])
        factory = LoggerFactory(create_redactor(), registry)
        a = factory.get('database')
        b = factory.get('database')
        assert a is b
        c = factory.get('communication')
        assert c is not a

    def test_clear_cache(self, tmp_path: Path) -> None:
        sink = JsonlFileSink(tmp_path / 'log.jsonl')
        registry = SinkRegistry([sink])
        factory = LoggerFactory(create_redactor(), registry)
        a = factory.get('x')
        factory.clear_cache()
        b = factory.get('x')
        assert a is not b
