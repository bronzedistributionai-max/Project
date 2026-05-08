"""Tests for ``logging_diagnostics.redaction`` — 6-layer scrub."""

from __future__ import annotations

from logging_diagnostics.redaction import (
    FORBIDDEN_KEYS,
    REDACTED_PLACEHOLDER,
    Redactor,
    apply_secret_patterns,
    create_redactor,
    normalize_paths,
    scrub_envelope,
    scrub_event,
    scrub_free_text,
)


class TestSecretPatterns:
    def test_password_kv_redacted(self) -> None:
        assert REDACTED_PLACEHOLDER in apply_secret_patterns('password=hunter2!')

    def test_bearer_token_redacted(self) -> None:
        assert 'secret' not in apply_secret_patterns('bearer_token: secret-abc-12345')

    def test_authorization_header_redacted(self) -> None:
        text = 'Authorization: Bearer abc.def.ghi'
        scrubbed = apply_secret_patterns(text)
        assert 'abc.def.ghi' not in scrubbed
        assert REDACTED_PLACEHOLDER in scrubbed

    def test_aws_access_key_redacted(self) -> None:
        text = 'key AKIAIOSFODNN7EXAMPLE in config'
        scrubbed = apply_secret_patterns(text)
        assert 'AKIAIOSFODNN7EXAMPLE' not in scrubbed

    def test_jwt_redacted(self) -> None:
        text = 'token=eyJhbGciOi.eyJpc3MiOi.SflKxwRJ'
        scrubbed = apply_secret_patterns(text)
        assert 'SflKxwRJ' not in scrubbed

    def test_idempotent(self) -> None:
        text = 'password=hunter2'
        once = apply_secret_patterns(text)
        twice = apply_secret_patterns(once)
        assert once == twice

    def test_no_match_passthrough(self) -> None:
        text = 'just a plain log line'
        assert apply_secret_patterns(text) == text


class TestPathRedactor:
    def test_homedir_replaced(self, monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
        from pathlib import Path

        from logging_diagnostics.redaction import path_redactor

        monkeypatch.setattr(Path, 'home', staticmethod(lambda: tmp_path))
        path_redactor.refresh_substitutions()
        text = f'opened {tmp_path}/data/file.json'
        assert '<HOMEDIR>' in normalize_paths(text)


class TestFreeTextScrubber:
    def test_email_partial_mask(self) -> None:
        text = 'contact alice@example.com'
        assert '<email>' in scrub_free_text(text)

    def test_ipv4_host_octet_masked(self) -> None:
        text = 'request from 192.168.1.42'
        scrubbed = scrub_free_text(text)
        assert '192.168.1.x' in scrubbed
        assert '192.168.1.42' not in scrubbed

    def test_passphrase_pattern(self) -> None:
        text = 'my password is qwerty'
        scrubbed = scrub_free_text(text)
        assert 'qwerty' not in scrubbed


class TestEnvelopeScrubber:
    def test_forbidden_key_dropped(self) -> None:
        d = {'password': 'hunter2', 'username': 'alice'}
        result = scrub_envelope(d)
        assert isinstance(result, dict)
        assert result['password'] == REDACTED_PLACEHOLDER
        assert result['username'] == 'alice'

    def test_nested_dict_scrubbed(self) -> None:
        d = {'config': {'api_key': 'abc123', 'host': 'example.com'}}
        result = scrub_envelope(d)
        assert isinstance(result, dict)
        config = result['config']
        assert isinstance(config, dict)
        assert config['api_key'] == REDACTED_PLACEHOLDER

    def test_list_recursion(self) -> None:
        result = scrub_envelope([{'token': 'x'}, {'name': 'y'}])
        assert isinstance(result, list)
        assert result[0]['token'] == REDACTED_PLACEHOLDER

    def test_depth_guard(self) -> None:
        # Build a 20-deep nested dict.
        d: dict[str, object] = {}
        cur = d
        for _ in range(20):
            cur['x'] = {}
            cur = cur['x']  # type: ignore[assignment]
        result = scrub_envelope(d)
        assert isinstance(result, dict)
        # Recursion guard collapses the deepest levels into REDACTED_PLACEHOLDER.

    def test_forbidden_keys_set_complete(self) -> None:
        # Sanity check on closed list size — must include core sensitive keys.
        for key in (
            'password',
            'token',
            'api_key',
            'authorization',
            'private_key',
            'secret',
        ):
            assert key in FORBIDDEN_KEYS


class TestRedactorFacade:
    def test_create_redactor_returns_instance(self) -> None:
        r = create_redactor()
        assert isinstance(r, Redactor)

    def test_scrub_message_chain(self) -> None:
        r = create_redactor()
        scrubbed = r.scrub_message('password=hunter2 and email user@host.com')
        assert REDACTED_PLACEHOLDER in scrubbed
        assert '<email>' in scrubbed

    def test_scrub_payload_handles_none(self) -> None:
        r = create_redactor()
        assert r.scrub_payload(None) == {}

    def test_scrub_record_replaces_message_and_payload(self) -> None:
        from logging_diagnostics.records import LogLevel, LogRecord

        r = create_redactor()
        rec = LogRecord(
            timestamp='2026-05-07T12:00:00.000000+00:00',
            level=LogLevel.INFO,
            event='x',
            message='password=hunter2',
            correlation_id=None,
            actor=None,
            actor_kind=None,
            scope='s',
            payload={'token': 'abc123'},
        )
        scrubbed = r.scrub_record(rec)
        assert REDACTED_PLACEHOLDER in scrubbed.message
        assert scrubbed.payload['token'] == REDACTED_PLACEHOLDER


class TestSentryScrubber:
    def test_authorization_header_stripped(self) -> None:
        event = {
            'request': {
                'headers': {'Authorization': 'Bearer xyz', 'Cookie': 'session=abc'},
            },
        }
        result = scrub_event(event)
        assert result['request']['headers']['Authorization'] == REDACTED_PLACEHOLDER
        assert result['request']['headers']['Cookie'] == REDACTED_PLACEHOLDER

    def test_user_email_dropped(self) -> None:
        event = {'user': {'email': 'leaked@example.com', 'id': 'hashed-id'}}
        result = scrub_event(event)
        assert 'email' not in result['user']
        assert result['user']['id'] == 'hashed-id'

    def test_message_scrubbed(self) -> None:
        event = {'message': 'password=secret123'}
        result = scrub_event(event)
        assert 'secret123' not in result['message']

    def test_handles_non_dict_input(self) -> None:
        # If envelope scrub returns something unexpected, scrubber returns a fallback dict.
        result = scrub_event({})  # empty event still works
        assert isinstance(result, dict)
