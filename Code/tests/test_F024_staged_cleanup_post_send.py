"""2026-04-24 — regression tests for AUDIT finding F-024.

F-024: ``api_client.call()`` always runs ``_cleanup_staged`` in its
``finally`` block for a file-bearing save. The cleanup's docstring
assumes the server copies each staged file synchronously inside the
RPC handler AND the response arrives only after the copy commits —
so the client's post-response delete is proven safe. That premise
breaks on a post-send transport failure: the response never arrives
even though the server may already be mid-copy. The client then
deletes the staged source from the share while the server handler
is still reading it — racing the two processes against the same
artifact and amplifying a transient network blip into attachment
loss or a partial save.

The fix: the ``finally`` cleanup is now conditional. If
``_post_rpc`` succeeds (response received) OR raises a PROVEN
pre-send error (``_is_pre_send_error(exc) == True``), cleanup runs
as before — safe because the server either finished or never saw
the request. For every other transport failure (read timeout,
socket reset, bare ``ConnectionError``), cleanup is SKIPPED and the
staged artifact is left for the server's existing orphan sweep
(``utils.upload_staging.cleanup_orphans``) to reap after the 1 h
TTL. Non-transport exceptions (``RPCError`` error envelopes,
``AuthenticationError``, serialization faults) still clean up —
those paths prove the server is NOT in flight.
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
def staged_call(monkeypatch):
    """Intercept ``_stage_file_specs`` / ``_cleanup_staged`` /
    ``_restore_file_specs`` / ``_post_rpc`` so each test can drive
    the classifier without touching real staging I/O.

    Returns a SimpleNamespace with:
        * ``api_client`` — the module under test
        * ``pairs``       — the ``(original, staged)`` list the mocked
                            stager produces
        * ``cleanup_calls`` — list; appended to whenever
                            ``_cleanup_staged`` runs
    """
    from modules import api_client

    pairs = [('C:/client/attach.pdf', 'STAGED::C:/client/attach.pdf')]
    cleanup_calls: list[list[tuple[str, str]]] = []

    def _fake_stage(kwargs):
        # Emulate the real in-place mutation: swap spec.src_path for the
        # staged path. Return an empty list when the caller provided no
        # file_specs — that's the real function's behaviour too.
        specs = kwargs.get('file_specs') or []
        if not specs:
            return []
        for spec in specs:
            spec.src_path = pairs[0][1]
        return list(pairs)

    def _fake_cleanup(received_pairs):
        cleanup_calls.append(list(received_pairs))

    def _fake_restore(kwargs, received_pairs):
        # Reverse the mutation so the caller's spec object is sane.
        by_staged = {s: o for o, s in received_pairs}
        for spec in (kwargs.get('file_specs') or []):
            original = by_staged.get(getattr(spec, 'src_path', None))
            if original is not None:
                spec.src_path = original

    monkeypatch.setattr(api_client, '_stage_file_specs', _fake_stage)
    monkeypatch.setattr(api_client, '_cleanup_staged', _fake_cleanup)
    monkeypatch.setattr(api_client, '_restore_file_specs', _fake_restore)
    # Bypass the real network: every test supplies its own _post_rpc.
    monkeypatch.setattr(api_client, '_dispatch_enabled', True)
    # Scope injection helper doesn't matter for these tests.
    monkeypatch.setattr(api_client, '_maybe_inject_scope', lambda *a, **k: None)
    monkeypatch.setattr(api_client, '_maybe_inject_query_limit', lambda *a, **k: None)

    return SimpleNamespace(
        api_client=api_client,
        pairs=pairs,
        cleanup_calls=cleanup_calls,
    )


def _make_file_specs():
    """Build a list with one FileSpec-like object whose src_path mirrors
    what the UI would hand to create_case."""
    return [SimpleNamespace(src_path='C:/client/attach.pdf', kind='attachment')]


# ── Happy path — response received → cleanup runs ──────────────────────

def test_successful_response_still_cleans_up_staged_files(staged_call):
    """Baseline: when the RPC completes successfully, staged files are
    deleted as before. The F-024 fix must not regress this path."""
    ns = staged_call

    def _ok_post(payload, timeout, *, qualified=None, **kw):
        return {'result': {'case_id': 42, 'version': 1}}

    with patch.object(ns.api_client, '_post_rpc', side_effect=_ok_post):
        result = ns.api_client.call(
            'case_service', 'create_case',
            fields={'mark_text': 'X'},
            file_specs=_make_file_specs(),
        )
    assert result == {'case_id': 42, 'version': 1}
    assert len(ns.cleanup_calls) == 1, (
        f'Expected cleanup to run on success. Got: {ns.cleanup_calls}'
    )


# ── Pre-send errors prove the server never saw the request → clean up ─

def test_pre_send_connect_timeout_cleans_up_staged_files(staged_call):
    """``ConnectTimeout`` PROVES the request did not reach the server —
    safe to delete the staged files immediately."""
    ns = staged_call

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise requests.ConnectTimeout('connect timed out')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise):
        with pytest.raises(requests.ConnectTimeout):
            ns.api_client.call(
                'case_service', 'create_case',
                fields={'mark_text': 'X'},
                file_specs=_make_file_specs(),
            )
    assert len(ns.cleanup_calls) == 1, (
        f'Pre-send error must still clean up (request never reached '
        f'server). Got: {ns.cleanup_calls}'
    )


def test_pre_send_connection_refused_cleans_up_staged_files(staged_call):
    """Connection-refused (classical pre-send signal) also cleans up."""
    ns = staged_call

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise requests.ConnectionError('connection refused by 10.0.0.10:8765')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise):
        with pytest.raises(requests.ConnectionError):
            ns.api_client.call(
                'case_service', 'create_case',
                fields={'mark_text': 'X'},
                file_specs=_make_file_specs(),
            )
    assert len(ns.cleanup_calls) == 1


# ── F-024 core: post-send errors skip cleanup ──────────────────────────

def test_post_send_read_timeout_skips_cleanup(staged_call):
    """F-024 regression: ``ReadTimeout`` is a post-send condition — the
    body already went out, the server may be mid-copy. Cleanup MUST NOT
    run; the orphan sweep will reap the staged file after the 1 h TTL."""
    ns = staged_call

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise requests.ReadTimeout('read timed out waiting for response')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise):
        with pytest.raises(requests.ReadTimeout):
            ns.api_client.call(
                'case_service', 'create_case',
                fields={'mark_text': 'X'},
                file_specs=_make_file_specs(),
            )
    assert not ns.cleanup_calls, (
        f'F-024 regression: post-send ReadTimeout triggered cleanup. '
        f'The staged file may still be open on the server. '
        f'Got: {ns.cleanup_calls}'
    )


def test_post_send_bare_connection_error_skips_cleanup(staged_call):
    """A generic ``ConnectionError`` without a clear pre-send signature
    (ConnectionReset, ProtocolError, server-closed-after-commit, etc.)
    must be treated as possibly post-send → skip cleanup."""
    ns = staged_call

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise requests.ConnectionError(
            'Connection reset by peer while reading response'
        )

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise):
        with pytest.raises(requests.ConnectionError):
            ns.api_client.call(
                'case_service', 'create_case',
                fields={'mark_text': 'X'},
                file_specs=_make_file_specs(),
            )
    assert not ns.cleanup_calls, (
        f'F-024 regression: post-send ConnectionError triggered cleanup. '
        f'Got: {ns.cleanup_calls}'
    )


def test_post_send_applies_to_update_case_too(staged_call):
    """The fix must also cover ``case_service.update_case`` — the
    finally cleanup path is shared between create and update."""
    ns = staged_call

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise requests.ReadTimeout('read timeout during update')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise):
        with pytest.raises(requests.ReadTimeout):
            ns.api_client.call(
                'case_service', 'update_case',
                case_id=5,
                fields={'mark_text': 'Y'},
                original_version=1,
                file_specs=_make_file_specs(),
            )
    assert not ns.cleanup_calls


# ── Non-transport errors still clean up (server is not in flight) ─────

def test_rpc_error_envelope_still_cleans_up_staged_files(staged_call):
    """When the server returns an error envelope (e.g. DatabaseError
    from case_service), the handler ran to completion — it's no longer
    reading the staged file. Cleanup is safe (and desirable; otherwise
    every server-side rejection would leak a staged file)."""
    ns = staged_call

    class _FakeRPCError(Exception):
        pass

    def _raise(payload, timeout, *, qualified=None, **kw):
        raise _FakeRPCError('server returned DatabaseError envelope')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_raise):
        with pytest.raises(_FakeRPCError):
            ns.api_client.call(
                'case_service', 'create_case',
                fields={'mark_text': 'X'},
                file_specs=_make_file_specs(),
            )
    assert len(ns.cleanup_calls) == 1, (
        f'Non-transport error must still clean up. Got: {ns.cleanup_calls}'
    )


# ── Calls WITHOUT file_specs are untouched ──────────────────────────────

def test_call_without_file_specs_is_unaffected_by_the_fix(staged_call):
    """A case save with no file_specs produces no staged pairs; neither
    the pre- nor post-fix behaviour cleans up anything, and the fix
    doesn't introduce any new warning spam for non-file calls."""
    ns = staged_call

    def _ok(payload, timeout, *, qualified=None, **kw):
        return {'result': None}

    with patch.object(ns.api_client, '_post_rpc', side_effect=_ok):
        ns.api_client.call(
            'case_service', 'create_case',
            fields={'mark_text': 'X'},
            file_specs=None,
        )
    # No pairs → no cleanup calls.
    assert len(ns.cleanup_calls) == 0 or ns.cleanup_calls == [[]], (
        f'Unexpected cleanup for a no-files call: {ns.cleanup_calls}'
    )
