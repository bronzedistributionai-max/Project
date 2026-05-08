r"""2026-04-24 — regression tests for AUDIT finding F-012.

F-012: LAN discovery is (intentionally) unauthenticated. A forged UDP
reply with the correct ``magic`` marker could make the first-run
wizard persist a SPLIT-BRAIN config — RPC pointing at the real server,
SMB pointing at an attacker-controlled host — because:

1. ``discover()`` de-duplicated replies by ``(host, port)`` only. A
   spoofed reply copying the legitimate server's ``host`` + ``port``
   but with a rogue ``hostname`` would OVERWRITE the real reply if it
   arrived first (or race it on a tie), hiding the genuine responder.
2. The wizard's ``_on_discover_servers`` built the ``files_root_unc`` /
   ``staging_unc`` fields from ``chosen['hostname']`` — the very field
   an attacker fully controls. So even without (1), selecting a row
   backed by a forged packet redirected SMB to
   ``\\ATTACKER\TMFiles\\*`` while RPC still went to the real server.

The fix:
  * Wizard derives UNC paths from ``chosen['host']`` — the same value
    that ``/health`` validates against the real server's token. No
    more use of the unauthenticated ``hostname`` field for persisted
    filesystem targets.
  * ``discover()`` now keys its de-dup map on ``(host, port, sender_ip)``
    so a forged packet from a different IP claiming the real server's
    (host, port) does NOT overwrite the genuine reply — both survive
    and the user sees the duplication in the picker.
"""

from __future__ import annotations

import ast
import json
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── (A) Wizard UNC derivation MUST NOT trust the hostname field ───────

def test_wizard_unc_paths_come_from_host_not_hostname():
    """F-012 regression: the wizard MUST derive UNC paths from the
    RPC-validated ``host``, not from the unauthenticated ``hostname``
    field of a discovery reply. Pre-fix, an attacker-controlled
    ``hostname`` steered SMB to the attacker while RPC went to the
    real server."""
    from ui.first_run_dialog import _client_unc_paths_from_host

    files_unc, staging_unc = _client_unc_paths_from_host('10.0.0.10')
    assert '10.0.0.10' in files_unc
    assert '10.0.0.10' in staging_unc
    assert r'\TMFiles\case_files' in files_unc
    assert r'\TMFiles\_staging' in staging_unc


def test_wizard_on_discover_does_not_build_unc_from_hostname_field():
    """F-012 regression (source-level guard): ``_on_discover_servers``
    must not reference the string ``hostname`` (the unauthenticated
    field) when constructing UNC paths. The picker's DISPLAY label
    elsewhere in the file may still use hostname for UX; this check
    is scoped to the discover handler only.
    """
    src_path = (
        Path(__file__).resolve().parents[1]
        / 'ui' / 'first_run_dialog.py'
    )
    tree = ast.parse(src_path.read_text(encoding='utf-8'), filename=str(src_path))

    offenders: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name != '_on_discover_servers':
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Constant) and sub.value == 'hostname':
                offenders.append(f'line {sub.lineno}')

    assert not offenders, (
        'F-012 regression: _on_discover_servers still references the '
        '"hostname" key. The wizard must derive UNC paths from "host" '
        f'only. Hits at: {offenders}'
    )


# ── (B) discover() dedup key distinguishes conflicting senders ────────

def test_discover_source_uses_sender_ip_in_dedup_key():
    """F-012 regression (source-level guard): ``discover()`` must
    incorporate ``sender_ip`` in its de-dup key so a forged packet
    from a different source IP cannot overwrite the legitimate one.
    Pre-fix the key was ``(desc["host"], desc["port"])``; post-fix
    it must also reference ``sender_ip``.
    """
    src_path = (
        Path(__file__).resolve().parents[1]
        / 'utils' / 'lan_discovery.py'
    )
    tree = ast.parse(src_path.read_text(encoding='utf-8'), filename=str(src_path))

    # Find the ``discover`` function body, then scan for a ``key = (...)``
    # assignment and confirm it names "sender_ip".
    has_sender_ip_in_key = False
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name != 'discover':
            continue
        for sub in ast.walk(node):
            # Match ``key = (something, something, something)``
            if (isinstance(sub, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == 'key'
                            for t in sub.targets)
                    and isinstance(sub.value, ast.Tuple)):
                # Any element referencing 'sender_ip' means the fix is
                # in place.
                for elt in sub.value.elts:
                    for inner in ast.walk(elt):
                        if (isinstance(inner, ast.Constant)
                                and inner.value == 'sender_ip'):
                            has_sender_ip_in_key = True

    assert has_sender_ip_in_key, (
        'F-012 regression: discover() de-dup key does not reference '
        '"sender_ip". A forged reply from a different source IP could '
        'still overwrite the legitimate reply under the same '
        '(host, port) key.'
    )


def test_parse_reply_carries_sender_ip_distinct_from_advertised_host():
    """Unit guard: the parser exposes ``sender_ip`` alongside the
    advertised ``host``, so the de-dup key in ``discover()`` has
    something meaningful to use."""
    from utils import lan_discovery

    body = json.dumps({
        'magic': lan_discovery.MAGIC_REPLY,
        'host': '10.0.0.10', 'port': 8765,
        'version': '9.9', 'hostname': 'SOMEHOST',
    }).encode('utf-8')

    legit = lan_discovery._parse_reply(body, '10.0.0.10')
    forged = lan_discovery._parse_reply(body, '10.0.0.99')

    assert legit is not None and forged is not None
    assert legit['host'] == forged['host'] == '10.0.0.10'
    assert legit['port'] == forged['port'] == 8765
    # Critical: ``sender_ip`` differs — this is what the dedup key
    # must leverage.
    assert legit['sender_ip'] == '10.0.0.10'
    assert forged['sender_ip'] == '10.0.0.99'


# ── End-to-end: discover() still surfaces the legitimate reply ─────────

def _free_udp_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]
    finally:
        s.close()


def test_discover_end_to_end_still_surfaces_legitimate_responder():
    """Smoke-test the fix: the happy path (single legitimate responder)
    must still return exactly that responder. The dedup-key change
    must not break normal LAN auto-discovery."""
    from utils import lan_discovery

    port = _free_udp_port()
    started = lan_discovery.start_responder(
        advertise_host='10.0.0.10', rpc_port=8765,
        version='9.9', listen_port=port,
    )
    assert started
    try:
        time.sleep(0.1)
        results = lan_discovery.discover(timeout=1.5, listen_port=port)
        assert any(
            r['host'] == '10.0.0.10' and r['port'] == 8765
            for r in results
        ), f'Legitimate reply missing from discover() output: {results}'
    finally:
        lan_discovery.stop_responder()
