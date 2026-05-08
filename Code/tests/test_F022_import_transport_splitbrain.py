"""2026-04-24 — regression tests for AUDIT finding F-022.

F-022: a client-side import write is two HTTP hops:
    1) POST /import/start           → server reserves a session
    2) POST /rpc  (with __session_id__) → server runs import_writer.write

``api_client.call()`` wraps the whole thing in a ``try/finally`` that
only calls ``_stop_import_session(handle)`` in its teardown. That
helper sets the LOCAL polling-thread stop flag and joins the thread —
but it does NOT tell the server to stop the import. If step 2 fails
after the request reached the server (ReadTimeout, socket reset),
the client stops polling and surfaces the error while the server
keeps writing until:
    * the import naturally finishes, OR
    * the 60-second ``_sweep_abandoned_sessions`` tick marks it cancelled.

Up to a minute of silent server-side writes after the user saw an
error. If the user retries in that window they either hit
``ImportInProgress`` or create duplicate rows.

The fix: when ``call()`` fails AFTER ``_start_import_session`` has
succeeded, fire a best-effort ``cancel_import(sid)`` so the server's
``import_writer.write`` notices ``cancel_event.is_set()`` on the next
batch boundary and rolls the whole transaction back. Only then stop
the local poller. On success paths and on error-envelope paths
(server already responded) the cancel is NOT fired — it would be a
wasted round-trip.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def import_call(monkeypatch):
    """Intercept session / staging / post_rpc / cancel helpers so each
    test drives only the branches it cares about. Returns a namespace
    with:
        * ``api_client``    — module under test
        * ``events``        — ordered list of (name, sid) tuples that
                              records the sequence of session-lifecycle
                              calls. Order matters for F-022: cancel
                              MUST happen before stop.
    """
    from modules import api_client

    events: list[tuple[str, str]] = []
    fake_sid = 'SID-F022-TEST'

    def _fake_start(kwargs):
        kwargs['__session_id__'] = fake_sid
        events.append(('start', fake_sid))
        return {'sid': fake_sid, 'stop_flag': None, 'thread': None}

    def _fake_stop(handle):
        events.append(('stop', handle['sid']))

    def _fake_cancel(sid):
        events.append(('cancel', sid))
        return True

    def _fake_stage(_kwargs):
        return []  # no file_specs in these tests

    def _fake_restore(_kwargs, _pairs):
        pass

    def _fake_cleanup(_pairs):
        pass

    monkeypatch.setattr(api_client, '_start_import_session', _fake_start)
    monkeypatch.setattr(api_client, '_stop_import_session', _fake_stop)
    monkeypatch.setattr(api_client, 'cancel_import', _fake_cancel)
    monkeypatch.setattr(api_client, '_stage_file_specs', _fake_stage)
    monkeypatch.setattr(api_client, '_restore_file_specs', _fake_restore)
    monkeypatch.setattr(api_client, '_cleanup_staged', _fake_cleanup)
    monkeypatch.setattr(api_client, '_dispatch_enabled', True)
    monkeypatch.setattr(api_client, '_maybe_inject_scope', lambda *a, **k: None)
    monkeypatch.setattr(api_client, '_maybe_inject_query_limit', lambda *a, **k: None)

    return SimpleNamespace(
        api_client=api_client,
        events=events,
        fake_sid=fake_sid,
    )


# ── F-022 core: post-send transport failure triggers remote cancel ─────

def test_read_timeout_after_start_triggers_server_cancel(import_call):
    """F-022 regression: a ReadTimeout on the /rpc leg must fire a
    best-effort cancel_import(sid) so the server-side import stops
    instead of running to completion unseen."""
    ns = import_call

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise requests.ReadTimeout('read timed out during import')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise):
        with pytest.raises(requests.ReadTimeout):
            ns.api_client.call(
                'import_writer', 'write',
                report=SimpleNamespace(new=[], duplicate=[]),
                on_duplicate='skip',
                scope='trademarks',
            )

    names = [e[0] for e in ns.events]
    assert 'cancel' in names, (
        f'F-022 regression: post-send transport failure did NOT trigger '
        f'cancel_import. Event sequence: {ns.events}'
    )


def test_cancel_fires_before_stop_on_transport_failure(import_call):
    """Order matters: the cancel must be sent BEFORE the local poller
    is shut down, otherwise the poller's own cancel-forwarding path
    (its own cancel_event) is gone and we have no fallback."""
    ns = import_call

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise requests.ReadTimeout('read timeout')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise):
        with pytest.raises(requests.ReadTimeout):
            ns.api_client.call(
                'import_writer', 'write',
                report=SimpleNamespace(new=[], duplicate=[]),
                on_duplicate='skip',
                scope='trademarks',
            )

    names = [e[0] for e in ns.events]
    # Expected ordering: start, cancel, stop. The (start, post_rpc,
    # stop) baseline the audit documented had NO cancel at all.
    assert names.index('cancel') < names.index('stop'), (
        f'F-022 regression: cancel_import must fire before '
        f'_stop_import_session. Got order: {names}'
    )


def test_bare_connection_error_also_triggers_cancel(import_call):
    """Any transport failure after the session was reserved needs to
    cancel server-side — not only ReadTimeout. Socket reset, bare
    ConnectionError, etc. all qualify."""
    ns = import_call

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise requests.ConnectionError('Connection reset by peer')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise):
        with pytest.raises(requests.ConnectionError):
            ns.api_client.call(
                'import_writer', 'write',
                report=SimpleNamespace(new=[], duplicate=[]),
                on_duplicate='skip',
                scope='trademarks',
            )
    assert any(e[0] == 'cancel' for e in ns.events)


def test_pre_send_error_also_triggers_cancel(import_call):
    """Even a pre-send error (ConnectTimeout) needs a cancel. The
    ``/import/start`` round-trip already reserved a session on the
    server — firing cancel immediately beats waiting 60 s for the
    abandonment sweep to tick."""
    ns = import_call

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise requests.ConnectTimeout('connect timed out')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise):
        with pytest.raises(requests.ConnectTimeout):
            ns.api_client.call(
                'import_writer', 'write',
                report=SimpleNamespace(new=[], duplicate=[]),
                on_duplicate='skip',
                scope='trademarks',
            )
    assert any(e[0] == 'cancel' for e in ns.events)


# ── Happy path and error-envelope path do NOT cancel ───────────────────

def test_successful_import_does_not_cancel(import_call):
    """Baseline: when /rpc returns a normal response (including error
    envelope from the server), cancel_import must NOT fire — the
    server handler has already completed, the session is either
    fulfilled or explicitly errored. Firing cancel anyway would be
    a wasted round-trip that races the session cleanup."""
    ns = import_call

    def _ok(payload, timeout, *, qualified=None, **kw):
        return {'result': {'inserted': 3, 'updated': 0}}

    with patch.object(ns.api_client, '_post_rpc', side_effect=_ok):
        result = ns.api_client.call(
            'import_writer', 'write',
            report=SimpleNamespace(new=[], duplicate=[]),
            on_duplicate='skip',
            scope='trademarks',
        )
    assert result == {'inserted': 3, 'updated': 0}
    names = [e[0] for e in ns.events]
    assert 'cancel' not in names, (
        f'Successful import must not cancel the session. Got: {ns.events}'
    )
    # Stop still fires for local thread cleanup.
    assert 'stop' in names


def test_error_envelope_does_not_cancel(import_call):
    """The server returned HTTP 200 with an error envelope (e.g.
    ImportFailedError): the handler already ran to completion. The
    session is done. No cancel needed."""
    ns = import_call

    def _ok_with_error(payload, timeout, *, qualified=None, **kw):
        return {'error': {
            '__type__': 'Exception',
            'class': 'ImportFailedError',
            'message': 'disk full',
            'args': ['disk full'],
            'extra': {},
        }}

    with patch.object(ns.api_client, '_post_rpc', side_effect=_ok_with_error):
        # ImportFailedError decodes to an exception and gets re-raised
        # by _raise_from_error_envelope — we catch broadly so the test
        # works whether the envelope resolves to a specific class or a
        # generic RPCError.
        with pytest.raises(Exception):
            ns.api_client.call(
                'import_writer', 'write',
                report=SimpleNamespace(new=[], duplicate=[]),
                on_duplicate='skip',
                scope='trademarks',
            )
    names = [e[0] for e in ns.events]
    assert 'cancel' not in names, (
        f'Error-envelope response means the server handler finished — '
        f'cancel_import is a wasted round-trip. Got: {ns.events}'
    )


# ── Best-effort semantics: cancel failure must not mask the real error ─

def test_cancel_failure_does_not_swallow_the_transport_error(import_call):
    """If cancel_import itself raises (network still broken), the
    original ReadTimeout must propagate — not the cancel's exception.
    Otherwise the user sees a misleading error that hides the root
    cause."""
    ns = import_call

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise requests.ReadTimeout('read timeout, original cause')

    def _cancel_boom(sid):
        ns.events.append(('cancel_failed', sid))
        raise RuntimeError('cancel round-trip also failed')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise), \
            patch.object(ns.api_client, 'cancel_import', side_effect=_cancel_boom):
        with pytest.raises(requests.ReadTimeout) as excinfo:
            ns.api_client.call(
                'import_writer', 'write',
                report=SimpleNamespace(new=[], duplicate=[]),
                on_duplicate='skip',
                scope='trademarks',
            )

    # Caller sees the original transport error.
    assert 'original cause' in str(excinfo.value)
    # And the cancel attempt was tried (best-effort).
    names = [e[0] for e in ns.events]
    assert 'cancel_failed' in names


# ── Non-import calls are untouched ─────────────────────────────────────

def test_non_import_call_does_not_start_session(import_call):
    """The import-session orchestration only activates for
    import_writer.write. A regular RPC must not touch the session
    machinery at all — no start, no cancel, no stop."""
    ns = import_call

    def _ok(payload, timeout, *, qualified=None, **kw):
        return {'result': []}

    with patch.object(ns.api_client, '_post_rpc', side_effect=_ok):
        ns.api_client.call('cases_db', 'get_all_with_status', scope='trademarks')

    assert ns.events == [], (
        f'Non-import call leaked into session machinery: {ns.events}'
    )
