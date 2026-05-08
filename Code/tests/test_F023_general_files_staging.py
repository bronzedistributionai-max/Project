r"""2026-04-24 — regression tests for AUDIT finding F-023.

F-023: ``case_service.create_case`` / ``update_case`` accept two
attachment channels — typed ``file_specs`` (list of FileSpec, each
with a ``src_path`` field) and non-typed ``general_files`` (plain
list of path strings). The client-side proxy in ``api_client.call()``
stages only ``file_specs`` before sending the RPC — ``general_files``
is forwarded to the server as raw client-local paths like
``C:\Users\Alice\Desktop\doc.pdf``. The server then hands the list
to ``file_manager.copy_files(case_id, files)`` which calls
``Path(src).is_file()`` on its OWN filesystem and fails deterministically
because the file lives on the client machine. The user sees a
"save completed with warnings" message, the row is saved but the
general attachments are not attached.

The fix: ``_stage_file_specs`` also walks ``kwargs["general_files"]``
and stages each path through ``upload_staging.stage_for_upload``.
``_restore_file_specs`` reverses the mutation on the caller's list
so the UI's internal state is not polluted. ``_cleanup_staged``
unchanged — pairs are uniform regardless of channel.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def staging_stubs(monkeypatch):
    """Replace upload_staging.stage_for_upload / is_already_staged /
    cleanup_staged with in-memory stubs so tests don't touch real
    disk. Returns a namespace holding:
        * ``api_client``      — module under test
        * ``staged_for``      — list of client-paths handed to staging
        * ``cleaned``         — list of server-paths cleaned up
    """
    from modules import api_client
    from utils import upload_staging

    staged_for: list[str] = []
    cleaned: list[str] = []

    def _fake_stage(src):
        staged_for.append(src)
        return f'STAGED::{src}'

    def _fake_is_already(src):
        return isinstance(src, str) and src.startswith('STAGED::')

    def _fake_cleanup(server_local):
        cleaned.append(server_local)

    monkeypatch.setattr(upload_staging, 'stage_for_upload', _fake_stage)
    monkeypatch.setattr(upload_staging, 'is_already_staged', _fake_is_already)
    monkeypatch.setattr(upload_staging, 'cleanup_staged', _fake_cleanup)

    monkeypatch.setattr(api_client, '_dispatch_enabled', True)
    monkeypatch.setattr(api_client, '_maybe_inject_scope', lambda *a, **k: None)
    monkeypatch.setattr(api_client, '_maybe_inject_query_limit', lambda *a, **k: None)

    return SimpleNamespace(
        api_client=api_client,
        staged_for=staged_for,
        cleaned=cleaned,
    )


def _make_spec(path: str) -> SimpleNamespace:
    """FileSpec-like object with a mutable src_path (matches the real
    dataclass contract used by case_service)."""
    return SimpleNamespace(src_path=path, kind='attachment')


# ── Core F-023: general_files gets staged on the outbound RPC ─────────

def test_general_files_are_staged_before_rpc_is_sent(staging_stubs):
    """F-023 regression: every entry in ``general_files`` must be
    rewritten to a server-local staged path before _post_rpc runs.
    Pre-fix the server received raw client paths and the copy
    silently failed.

    Note the snapshot trick: ``kwargs`` is mutated in place during
    staging and RESTORED in the finally block, so we must record
    state AT THE MOMENT _post_rpc fires — not by reference after
    call() returns."""
    ns = staging_stubs

    captured: dict = {}

    def _capture_post(payload, timeout, *, qualified=None, **kw):
        # Snapshot string values (no deep copy needed for a list of str).
        gf = payload['kwargs'].get('general_files') or []
        captured['general_files_at_send'] = list(gf)
        return {'result': {'case_id': 1, 'version': 1}}

    general = [r'C:\client\doc1.pdf', r'C:\client\doc2.pdf']
    with patch.object(ns.api_client, '_post_rpc', side_effect=_capture_post):
        ns.api_client.call(
            'case_service', 'create_case',
            fields={'mark_text': 'X'},
            general_files=list(general),
        )

    sent = captured['general_files_at_send']
    assert sent, 'general_files missing from outgoing kwargs at send time'
    for orig, sent_path in zip(general, sent):
        assert sent_path == f'STAGED::{orig}', (
            f'F-023 regression: general_files[{general.index(orig)}] was '
            f'sent as {sent_path!r} instead of a staged path.'
        )
    # Both original paths went through the stager.
    assert set(ns.staged_for) >= set(general)


def test_general_files_alongside_file_specs_are_both_staged(staging_stubs):
    """Mixed-channel save: typed + non-typed attachments in the same
    call. Both must be staged; both must be cleaned up on success."""
    ns = staging_stubs

    captured: dict = {}

    def _capture_post(payload, timeout, *, qualified=None, **kw):
        # Snapshot the staged paths AT SEND TIME — the values in
        # payload['kwargs'] get restored to originals after the call.
        specs = payload['kwargs'].get('file_specs') or []
        captured['spec_paths_at_send'] = [s.src_path for s in specs]
        gf = payload['kwargs'].get('general_files') or []
        captured['general_files_at_send'] = list(gf)
        return {'result': {'case_id': 1, 'version': 1}}

    specs = [_make_spec(r'C:\client\logo.png')]
    general = [r'C:\client\supporting.pdf']
    with patch.object(ns.api_client, '_post_rpc', side_effect=_capture_post):
        ns.api_client.call(
            'case_service', 'create_case',
            fields={'mark_text': 'X'},
            file_specs=specs,
            general_files=list(general),
        )

    assert captured['spec_paths_at_send'] == [r'STAGED::C:\client\logo.png']
    assert captured['general_files_at_send'] == [r'STAGED::C:\client\supporting.pdf']
    # Cleanup visited BOTH staged paths.
    assert set(ns.cleaned) == {
        r'STAGED::C:\client\logo.png',
        r'STAGED::C:\client\supporting.pdf',
    }


def test_general_files_list_is_restored_to_original_paths_after_call(staging_stubs):
    """The caller's list must NOT be left holding server-local paths.
    Pre-fix ``_restore_file_specs`` only walked ``file_specs``; after
    the fix it also reverses the in-place mutation on
    ``kwargs['general_files']``."""
    ns = staging_stubs

    at_send: dict = {}

    def _ok(payload, timeout, *, qualified=None, **kw):
        # Snapshot what hit the wire — confirms staging happened.
        gf = payload['kwargs'].get('general_files') or []
        at_send['paths'] = list(gf)
        return {'result': {'case_id': 1, 'version': 1}}

    general = [r'C:\client\doc.pdf']
    with patch.object(ns.api_client, '_post_rpc', side_effect=_ok):
        ns.api_client.call(
            'case_service', 'create_case',
            fields={'mark_text': 'X'},
            general_files=general,
        )
    # At send time the path was staged.
    assert at_send['paths'] == [r'STAGED::C:\client\doc.pdf']
    # But the caller's own list is now back to the original path.
    assert general == [r'C:\client\doc.pdf'], (
        f'F-023 regression: general_files was left mutated with a '
        f'server-local path: {general}'
    )


# ── Already-staged paths are not re-staged ─────────────────────────────

def test_already_staged_general_files_are_not_restaged(staging_stubs):
    """If a caller somehow passes an already-staged path (unlikely but
    possible), it must NOT be restaged — same contract as file_specs."""
    ns = staging_stubs

    def _ok(payload, timeout, *, qualified=None, **kw):
        return {'result': {'case_id': 1, 'version': 1}}

    pre_staged = r'STAGED::C:\client\doc.pdf'
    with patch.object(ns.api_client, '_post_rpc', side_effect=_ok):
        ns.api_client.call(
            'case_service', 'create_case',
            fields={'mark_text': 'X'},
            general_files=[pre_staged],
        )
    # Stager was never called for the already-staged path.
    assert pre_staged not in ns.staged_for


# ── Empty / None general_files is a no-op ──────────────────────────────

def test_none_general_files_is_a_no_op(staging_stubs):
    ns = staging_stubs

    def _ok(payload, timeout, *, qualified=None, **kw):
        assert payload['kwargs'].get('general_files') is None
        return {'result': {'case_id': 1, 'version': 1}}

    with patch.object(ns.api_client, '_post_rpc', side_effect=_ok):
        ns.api_client.call(
            'case_service', 'create_case',
            fields={'mark_text': 'X'},
            general_files=None,
        )
    assert ns.staged_for == []


def test_empty_list_general_files_is_a_no_op(staging_stubs):
    ns = staging_stubs

    def _ok(payload, timeout, *, qualified=None, **kw):
        return {'result': {'case_id': 1, 'version': 1}}

    with patch.object(ns.api_client, '_post_rpc', side_effect=_ok):
        ns.api_client.call(
            'case_service', 'create_case',
            fields={'mark_text': 'X'},
            general_files=[],
        )
    assert ns.staged_for == []


# ── update_case has the same protection ────────────────────────────────

def test_update_case_also_stages_general_files(staging_stubs):
    """The staging hook activates for BOTH create_case and update_case.
    Without this, client-mode edits that add new attachments would
    regress back to F-023 even if creates worked."""
    ns = staging_stubs

    captured: dict = {}

    def _capture(payload, timeout, *, qualified=None, **kw):
        gf = payload['kwargs'].get('general_files') or []
        captured['general_files_at_send'] = list(gf)
        return {'result': {'case_id': 1, 'version': 2}}

    with patch.object(ns.api_client, '_post_rpc', side_effect=_capture):
        ns.api_client.call(
            'case_service', 'update_case',
            case_id=1, original_version=1,
            fields={'mark_text': 'Y'},
            general_files=[r'C:\client\new_attachment.pdf'],
        )
    assert captured['general_files_at_send'] == [
        r'STAGED::C:\client\new_attachment.pdf'
    ]


# ── F-024 interaction: post-send failure must NOT clean up general files ─

def test_post_send_failure_skips_cleanup_of_staged_general_files(staging_stubs):
    """F-023 × F-024 composition: when ``general_files`` is staged and
    the RPC then fails with a post-send error (ReadTimeout), the
    staged files must be LEFT on the share for the server orphan
    sweeper — same rule F-024 enforces for file_specs."""
    ns = staging_stubs
    import requests

    def _read_timeout(payload, timeout, *, qualified=None, **kw):
        raise requests.ReadTimeout('read timed out')

    with patch.object(ns.api_client, '_post_rpc', side_effect=_read_timeout):
        with pytest.raises(requests.ReadTimeout):
            ns.api_client.call(
                'case_service', 'create_case',
                fields={'mark_text': 'X'},
                general_files=[r'C:\client\doc.pdf'],
            )
    # The path WAS staged (outbound mutation happened before _post_rpc).
    assert ns.staged_for == [r'C:\client\doc.pdf']
    # But cleanup was SKIPPED (F-024 rule applies to all staged paths).
    assert ns.cleaned == [], (
        f'F-023 × F-024 regression: post-send failure cleaned up staged '
        f'general_files. The server may still be reading them. '
        f'Cleaned: {ns.cleaned}'
    )
