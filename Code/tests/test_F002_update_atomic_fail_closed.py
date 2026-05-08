"""2026-04-24 — regression tests for AUDIT finding F-002.

F-002: ``app_config.update_atomic`` recovered from a malformed
``app_config.json`` by starting from ``raw = {}`` and writing the
caller's partial updates to disk. The original malformed content
was silently OVERWRITTEN. When ``tls_cert.ensure_self_signed_cert``
triggered this path during server startup (non-loopback bind with
auto-gen enabled), the malformed config was converted into a
three-key JSON file containing ONLY ``tls_cert_path`` /
``tls_key_path`` / ``tls_fingerprint`` — role, token, host, and
every other setting lost.

The fix: ``update_atomic`` now raises ``ConfigError`` when the
target file exists but cannot be parsed as a JSON dict. The original
malformed content stays on disk so the operator can debug and
repair. Callers that already handle ``update_atomic`` failures
gracefully (e.g. ``tls_cert`` wraps the call in
``except Exception: logger.warning(...)``) continue to work — they
now skip the persistence but the current run still uses the
generated cert paths.

Missing-file path is UNCHANGED (that's a legitimate first-run
bootstrap case, not a malformed-config case).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def _isolated_config(monkeypatch, tmp_path):
    """Redirect ``app_config.CONFIG_PATH`` at a temp file per test,
    resetting the module cache around the test."""
    from utils import app_config

    cfg_path = tmp_path / 'app_config.json'
    monkeypatch.setattr(app_config, 'CONFIG_PATH', cfg_path)
    app_config.invalidate_cache()
    yield cfg_path
    app_config.invalidate_cache()


# ── F-002 core: malformed JSON must not be overwritten ────────────────

def test_malformed_json_raises_instead_of_overwriting(_isolated_config):
    """F-002 regression: a corrupt ``app_config.json`` must NOT be
    replaced by a new file containing only the caller's partial
    updates. The function must raise and leave the original content
    untouched."""
    from utils import app_config
    from utils.app_config import ConfigError

    malformed = '{ this is not valid json: { ... '
    _isolated_config.write_text(malformed, encoding='utf-8')

    with pytest.raises(ConfigError) as excinfo:
        app_config.update_atomic({
            'tls_cert_path': '/path/to/cert.crt',
            'tls_key_path': '/path/to/key.key',
            'tls_fingerprint': 'aa:bb:cc',
        }, skip_token_reencrypt=True)

    # Error names the problem so the operator can find it.
    msg = str(excinfo.value).lower()
    assert 'malformed' in msg or 'parse' in msg or 'json' in msg, (
        f'Expected error message to name the parsing problem. Got: {excinfo.value}'
    )

    # Original malformed content preserved byte-for-byte.
    on_disk = _isolated_config.read_text(encoding='utf-8')
    assert on_disk == malformed, (
        f'F-002 regression: malformed content was overwritten. '
        f'Original: {malformed!r}\nOn-disk: {on_disk!r}'
    )


def test_non_dict_json_raises_instead_of_overwriting(_isolated_config):
    """Same fail-closed semantics for a file that IS valid JSON but
    the root is not an object (e.g. a list, a number). Pre-fix
    ``if not isinstance(raw, dict): raw = {}`` silently reset to
    empty; the post-fix treats this as malformed."""
    from utils import app_config
    from utils.app_config import ConfigError

    _isolated_config.write_text('["not", "a", "dict"]', encoding='utf-8')

    with pytest.raises(ConfigError):
        app_config.update_atomic({'tls_fingerprint': 'xx'})

    on_disk = _isolated_config.read_text(encoding='utf-8')
    assert on_disk == '["not", "a", "dict"]', (
        'F-002 regression: non-dict JSON was replaced by a dict — '
        'the original is no longer visible for debugging.'
    )


# ── Happy paths: missing + valid config still work ────────────────────

def test_missing_file_still_writes_fresh_config(_isolated_config):
    """The missing-file path is a legitimate first-run bootstrap
    case (e.g. server auto-generates TLS before a config exists).
    Pre-fix and post-fix behaviour must match: create a fresh file
    from the updates."""
    from utils import app_config

    assert not _isolated_config.exists()

    app_config.update_atomic({'tls_cert_path': '/x/cert.crt'})

    assert _isolated_config.exists()
    on_disk = json.loads(_isolated_config.read_text(encoding='utf-8'))
    assert on_disk == {'tls_cert_path': '/x/cert.crt'}


def test_valid_existing_config_merges_updates_unchanged(_isolated_config):
    """Baseline: a valid existing dict is merged with the updates
    as before. The fail-closed fix must not regress the happy path."""
    from utils import app_config

    _isolated_config.write_text(
        json.dumps({'role': 'server', 'version': '1.0', 'token': 'x' * 64}),
        encoding='utf-8',
    )

    app_config.update_atomic(
        {'tls_cert_path': '/x/cert.crt', 'tls_fingerprint': 'aa:bb'},
        skip_token_reencrypt=True,
    )

    on_disk = json.loads(_isolated_config.read_text(encoding='utf-8'))
    # Pre-existing keys preserved; TLS keys added.
    assert on_disk['role'] == 'server'
    assert on_disk['version'] == '1.0'
    assert on_disk['token'] == 'x' * 64
    assert on_disk['tls_cert_path'] == '/x/cert.crt'
    assert on_disk['tls_fingerprint'] == 'aa:bb'


# ── tls_cert.ensure_self_signed_cert composes gracefully ──────────────

def test_tls_cert_caller_treats_malformed_as_non_fatal_warning(
    _isolated_config, monkeypatch, caplog, tmp_path,
):
    """End-to-end composition test: when tls_cert.ensure_self_signed_cert
    tries to persist its generated paths and the config is malformed,
    the new ConfigError is caught by the existing
    ``except Exception: logger.warning(...)`` wrapper. The current
    run continues with the generated cert; the persistence fails
    loudly in the log but the original malformed config is preserved
    for repair.
    """
    import logging
    from utils import app_config, tls_cert

    malformed = '{ broken json, again'
    _isolated_config.write_text(malformed, encoding='utf-8')

    # Stub out the expensive crypto + disk operations — we're only
    # checking how the persistence layer handles the malformed config.
    # ``_default_tls_dir`` pointing at a non-existent path ensures the
    # "no existing cert" branch fires naturally (without globally
    # patching Path.exists, which would break target.exists() inside
    # update_atomic).
    _fake_cert = tmp_path / 'fake' / 'server.crt'
    _fake_key = tmp_path / 'fake' / 'server.key'
    monkeypatch.setattr(
        tls_cert, '_generate_cert_and_key',
        lambda out_dir, advertise_host: (_fake_cert, _fake_key),
    )
    monkeypatch.setattr(
        tls_cert, '_default_tls_dir', lambda: tmp_path / 'fake' / 'tls',
    )
    monkeypatch.setattr(
        tls_cert, 'certificate_fingerprint', lambda path: 'fake-fp',
    )
    monkeypatch.setattr(tls_cert, 'is_available', lambda: True)

    with caplog.at_level(logging.WARNING, logger='utils.tls_cert'):
        result = tls_cert.ensure_self_signed_cert(advertise_host='host')

    # The function returned the generated paths — the current run can
    # still serve TLS even though persistence failed.
    assert result == (_fake_cert, _fake_key)

    # A WARNING log entry documents the persistence failure so the
    # operator knows the config needs manual repair.
    msgs = [r.getMessage() for r in caplog.records]
    assert any('could not persist paths' in m for m in msgs), (
        f'Expected a warning naming the persistence failure. Got: {msgs}'
    )

    # CRITICAL: original malformed content preserved on disk.
    on_disk = _isolated_config.read_text(encoding='utf-8')
    assert on_disk == malformed, (
        f'F-002 regression: tls_cert write path destroyed the malformed '
        f'config anyway. On-disk: {on_disk!r}'
    )
