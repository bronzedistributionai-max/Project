"""tests/test_api_client_F18_F19_F20.py
============================================================================
P4 Day 5 regression tests for three findings in ``modules/api_client.py``:

  F-18  — six callers (health, get_diagnostic, poll_changes, _post_rpc,
          _start_import_session inc. _poll_loop, cancel_import) skipped
          ``_snapshot()`` and read ``_session`` / ``_base_url`` as free
          variables. A concurrent ``configure()`` could swap both
          globals between the read and the request, producing a torn
          (old session, new url) pair or a closed-session ValueError.

          Post-fix: every caller routes through _snapshot(), which
          returns the pair atomically under _lock.

  F-19  — ``cancel_import`` swallowed every exception at DEBUG level.
          A 401 from a server that had rotated its token mid-import
          vanished silently; the UI thought the cancel landed but the
          import kept writing.

          Post-fix: returns bool. 401/403 + transport errors log at
          WARNING; 404 (session already finished) logs at DEBUG and
          returns True (cancel is moot).

  F-20  — ``excel_importer`` proxy was registered but missing from
          every policy table (LONG_TIMEOUTS / IDEMPOTENT_FUNCTIONS).
          Large-workbook reads timed out at the 60 s default and
          retried as if non-idempotent (they are read-only).

          Post-fix: read_file → 600 s timeout; read_file +
          get_sheet_names + get_headers all in IDEMPOTENT_FUNCTIONS.
"""

from __future__ import annotations

import logging
from unittest import mock

import pytest
import requests

from modules import api_client


# ────────────────────────────────────────────────────────────────────────
# Fixtures
# ────────────────────────────────────────────────────────────────────────
@pytest.fixture(autouse=True)
def _isolated_api_client(monkeypatch):
    """Reset api_client globals around every test in this file."""
    api_client._reset_test_state()
    yield
    api_client._reset_test_state()


def _configured_session(*, mock_session: requests.Session, base_url: str = 'http://test') -> None:
    """Install a pre-built session into api_client without a real configure()."""
    with api_client._lock:
        api_client._session = mock_session
        api_client._base_url = base_url
        api_client._token = 'unit-test-token'


# ────────────────────────────────────────────────────────────────────────
# F-18: snapshot retrofit
# ────────────────────────────────────────────────────────────────────────
def test_F18_health_uses_snapshot_not_module_globals():
    """health() must capture (session, base) under _lock — proven by
    swapping _session AFTER snapshot is taken inside health()."""
    captured: dict = {}
    real_snapshot = api_client._snapshot

    def _spy_snapshot():
        s, base = real_snapshot()
        captured['snapshot_session'] = s
        captured['snapshot_base'] = base
        # Simulate a configure() landing between snapshot and the
        # downstream .get() — health() must use the snapshot, NOT the
        # newly-installed _session.
        with api_client._lock:
            api_client._session = mock.Mock(spec=requests.Session)
            api_client._session.get.side_effect = AssertionError(
                'health() reached the post-swap session — snapshot was ignored'
            )
            api_client._base_url = 'http://post-swap'
        return s, base

    sess = mock.Mock(spec=requests.Session)
    resp = mock.Mock()
    resp.json.return_value = {'ok': True}
    resp.raise_for_status.return_value = None
    sess.get.return_value = resp

    _configured_session(mock_session=sess, base_url='http://pre-swap')

    with mock.patch.object(api_client, '_snapshot', _spy_snapshot):
        result = api_client.health()

    assert result == {'ok': True}
    sess.get.assert_called_once()
    args, _kw = sess.get.call_args
    assert args[0] == 'http://pre-swap/health', \
        'health() used the post-swap base — F-18 not enforced'


def test_F18_get_diagnostic_uses_snapshot_not_module_globals():
    """get_diagnostic() must use the pre-swap snapshot."""
    sess = mock.Mock(spec=requests.Session)
    resp = mock.Mock()
    resp.status_code = 200
    resp.json.return_value = {'ok': True}
    sess.get.return_value = resp
    _configured_session(mock_session=sess, base_url='http://pre-swap')

    real_snapshot = api_client._snapshot

    def _spy_snapshot():
        s, base = real_snapshot()
        with api_client._lock:
            api_client._session = mock.Mock()
            api_client._base_url = 'http://post-swap'
        return s, base

    with mock.patch.object(api_client, '_snapshot', _spy_snapshot):
        api_client.get_diagnostic()

    sess.get.assert_called_once()
    assert sess.get.call_args[0][0] == 'http://pre-swap/diagnostic'


def test_F18_post_rpc_pins_snapshot_across_retry_loop():
    """_post_rpc() captures snapshot ONCE before the retry loop. Even
    if a configure() lands between attempts, retries reuse the pinned
    pair."""
    resp_503 = mock.Mock()
    resp_503.status_code = 503
    resp_503.headers = {}
    resp_503.json.return_value = {}
    resp_503.text = ''
    resp_200 = mock.Mock()
    resp_200.status_code = 200
    resp_200.text = '{"result": "ok"}'

    responses = [resp_503, resp_200]
    swap_count = {'n': 0}

    sess = mock.Mock(spec=requests.Session)
    base_used: list[str] = []

    def _post_then_swap(url, *args, **kwargs):
        base_used.append(url)
        result = responses[swap_count['n']]
        swap_count['n'] += 1
        if swap_count['n'] == 1:
            # After the FIRST attempt (which 503'd), swap globals to
            # a session that would explode if the retry path read
            # them — proving the snapshot is pinned across attempts.
            with api_client._lock:
                bad = mock.Mock()
                bad.post.side_effect = AssertionError(
                    '_post_rpc retried against the post-swap session'
                )
                api_client._session = bad
                api_client._base_url = 'http://post-swap'
        return result

    sess.post.side_effect = _post_then_swap

    _configured_session(mock_session=sess, base_url='http://pinned')

    with mock.patch('modules.api_client.time.sleep'):
        out = api_client._post_rpc(
            {'rpc': 'cases_db.get_filtered', 'args': []},
            timeout=5.0,
            qualified='cases_db.get_filtered',
        )

    assert out == {'result': 'ok'}
    assert swap_count['n'] == 2, 'retry loop should fire twice'
    # Both attempts must have hit the pinned base URL.
    assert all(url.startswith('http://pinned/rpc') for url in base_used), \
        f'F-18: retry leaked to post-swap base: {base_used}'


def test_issue6_idempotent_stale_keepalive_retries_immediately_without_warning(
    caplog,
):
    """Issue 6: the classic stale pooled socket must not incur a 0.5 s
    backoff + WARNING when the call is idempotent.

    Sequence pinned from app.log:
      1. attempt 1 hits ``RemoteDisconnected('Remote end closed connection
         without response')`` on a reused keep-alive socket.
      2. attempt 2 opens a fresh connection and succeeds immediately.

    Post-fix invariant:
      * idempotent call retries immediately
      * no WARNING "backing off 0.5s" log is emitted
      * a low-noise DEBUG breadcrumb records the stale-socket recovery
    """
    sess = mock.Mock(spec=requests.Session)
    resp = mock.Mock()
    resp.status_code = 200
    resp.text = '{"result": "ok"}'
    sess.post.side_effect = [
        requests.ConnectionError(
            "('Connection aborted.', RemoteDisconnected("
            "'Remote end closed connection without response'))"
        ),
        resp,
    ]
    _configured_session(mock_session=sess, base_url='http://pinned')

    with mock.patch.object(
        api_client._shutdown_event,
        'wait',
        side_effect=AssertionError('stale keep-alive retry must be immediate'),
    ):
        with caplog.at_level(logging.DEBUG, logger='modules.api_client'):
            out = api_client._post_rpc(
                {'rpc': 'cases_db.get_filtered', 'args': []},
                timeout=5.0,
                qualified='cases_db.get_filtered',
            )

    assert out == {'result': 'ok'}
    assert sess.post.call_count == 2
    assert not any(
        rec.levelno >= logging.WARNING and 'backing off' in rec.message
        for rec in caplog.records
    ), 'stale keep-alive should not emit the generic WARNING/backoff log'
    assert any(
        'stale keep-alive socket' in rec.message for rec in caplog.records
    ), 'expected DEBUG breadcrumb for stale keep-alive fast-path'


def test_issue6_non_idempotent_stale_keepalive_is_not_auto_retried(caplog):
    """Issue 6 safety rail: the stale-keepalive fast-path is for
    IDEMPOTENT calls only.

    The same surface error on a non-idempotent write could, in theory,
    hide a server-side fault after the request landed. We must preserve
    the existing "do not retry duplicate-risk writes" contract.
    """
    sess = mock.Mock(spec=requests.Session)
    sess.post.side_effect = requests.ConnectionError(
        "('Connection aborted.', RemoteDisconnected("
        "'Remote end closed connection without response'))"
    )
    _configured_session(mock_session=sess, base_url='http://pinned')

    with caplog.at_level(logging.WARNING, logger='modules.api_client'):
        with pytest.raises(api_client.RPCError, match='unreachable after retries'):
            api_client._post_rpc(
                {'rpc': 'status_db.add', 'args': []},
                timeout=5.0,
                qualified='status_db.add',
            )

    assert sess.post.call_count == 1
    assert any(
        'not retrying to avoid duplicate writes' in rec.message
        for rec in caplog.records
    ), 'non-idempotent writes must keep the duplicate-risk guard'


def test_F18_snapshot_raises_when_not_configured():
    """All snapshot consumers must propagate the not-configured error."""
    api_client._session = None
    api_client._base_url = ''

    with pytest.raises(RuntimeError, match='not configured'):
        api_client.health()
    with pytest.raises(RuntimeError, match='not configured'):
        api_client.get_diagnostic()
    with pytest.raises(RuntimeError, match='not configured'):
        api_client.poll_changes(0)


# ────────────────────────────────────────────────────────────────────────
# F-19: cancel_import auth-error visibility
# ────────────────────────────────────────────────────────────────────────
def test_F18_snapshot_self_heals_illegal_non_loopback_http_downgrade(caplog):
    """A rogue downgrade to plaintext HTTP must be repaired before any
    caller can dispatch traffic through the torn runtime state."""
    api_client.configure(
        base_url='https://srv.lan:8765',
        token='T' * 32,
        verify=False,
        tls_fingerprint='a' * 64,
    )
    bad_session = mock.Mock(spec=requests.Session)
    with api_client._lock:
        api_client._session = bad_session
        api_client._base_url = 'http://srv.lan:8765'

    with caplog.at_level(logging.CRITICAL, logger='modules.api_client'):
        sess, base = api_client._snapshot()

    assert base == 'https://srv.lan:8765'
    assert sess is api_client._session
    assert sess is not bad_session
    bad_session.close.assert_called_once()
    assert any('self-healed the client' in rec.message for rec in caplog.records), \
        'Expected a CRITICAL repair log for the illegal HTTP downgrade'


def test_F19_cancel_import_returns_true_on_2xx():
    sess = mock.Mock(spec=requests.Session)
    resp = mock.Mock()
    resp.status_code = 200
    sess.post.return_value = resp
    _configured_session(mock_session=sess)

    assert api_client.cancel_import('sid-abc') is True


def test_F19_cancel_import_returns_false_and_warns_on_401(caplog):
    """The F-19 root scenario: token rotated mid-import → server
    rejects cancel with 401. Must surface at WARNING, not vanish."""
    sess = mock.Mock(spec=requests.Session)
    resp = mock.Mock()
    resp.status_code = 401
    sess.post.return_value = resp
    _configured_session(mock_session=sess)

    with caplog.at_level(logging.WARNING, logger='modules.api_client'):
        result = api_client.cancel_import('sid-abc')

    assert result is False
    assert any('401' in rec.message and 'sid-abc' in rec.message
               for rec in caplog.records), \
        'F-19: 401 must produce a WARNING log mentioning the session id'


def test_F19_cancel_import_returns_false_and_warns_on_403(caplog):
    sess = mock.Mock(spec=requests.Session)
    resp = mock.Mock()
    resp.status_code = 403
    sess.post.return_value = resp
    _configured_session(mock_session=sess)

    with caplog.at_level(logging.WARNING, logger='modules.api_client'):
        result = api_client.cancel_import('sid-abc')

    assert result is False
    assert any('403' in rec.message for rec in caplog.records)


def test_F19_cancel_import_returns_true_on_404(caplog):
    """404 = session already finished. Cancel is moot — return True
    so the UI doesn't surface a spurious 'cancel may not have landed'."""
    sess = mock.Mock(spec=requests.Session)
    resp = mock.Mock()
    resp.status_code = 404
    sess.post.return_value = resp
    _configured_session(mock_session=sess)

    with caplog.at_level(logging.DEBUG, logger='modules.api_client'):
        result = api_client.cancel_import('sid-abc')

    assert result is True
    # Should NOT log at WARNING for 404.
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert not warnings, '404 must not produce WARNING logs'


def test_F19_cancel_import_returns_false_and_warns_on_transport_error(caplog):
    sess = mock.Mock(spec=requests.Session)
    sess.post.side_effect = requests.ConnectionError('network down')
    _configured_session(mock_session=sess)

    with caplog.at_level(logging.WARNING, logger='modules.api_client'):
        result = api_client.cancel_import('sid-abc')

    assert result is False
    assert any('transport error' in rec.message.lower()
               for rec in caplog.records)


def test_F19_cancel_import_returns_false_when_not_configured():
    api_client._session = None
    api_client._base_url = ''
    assert api_client.cancel_import('sid-abc') is False


def test_F19_cancel_import_returns_false_for_empty_session_id():
    assert api_client.cancel_import('') is False


# ────────────────────────────────────────────────────────────────────────
# F-20: excel_importer policy entries
# ────────────────────────────────────────────────────────────────────────
def test_F20_excel_importer_read_file_has_long_timeout():
    """Large workbook reads need ≥ 5 minutes. Default 60 s is not
    enough for SMB-backed 50 MB files."""
    assert 'excel_importer.read_file' in api_client.LONG_TIMEOUTS
    timeout = api_client.LONG_TIMEOUTS['excel_importer.read_file']
    assert timeout >= 300.0, \
        f'F-20: read_file timeout too short ({timeout}s); need ≥ 300s'


def test_F20_excel_importer_reads_are_idempotent():
    """All three excel_importer functions are read-only; safe to
    retry the entire backoff schedule on transport failure."""
    for fn in ('excel_importer.read_file',
               'excel_importer.get_sheet_names',
               'excel_importer.get_headers'):
        assert fn in api_client.IDEMPOTENT_FUNCTIONS, \
            f'F-20: {fn} missing from IDEMPOTENT_FUNCTIONS'
