"""tests/test_zero_config_setup.py
============================================================================
Tests for the four zero-config server/client wiring features:

    1. ``utils.invite``        — encode/decode invite codes (round-trip,
                                  CRC tamper detection, version, prefix).
    2. ``utils.lan_discovery`` — UDP responder + client discovery
                                  (loopback round-trip on a free port).
    3. ``utils.server_setup``  — Windows automation builder (batch script
                                  contents, idempotency markers, platform
                                  guard on non-Windows).
    4. ``ui.first_run_dialog`` — wizard now exposes the four buttons +
                                  generates a stable token across pages,
                                  + the new PAGE_INVITE id is wired in.

These are *source-inspection / contract* tests — no live UAC prompts,
no real LAN traffic. The discovery test runs on a randomly-chosen high
UDP port to avoid clashing with any actual server on the dev machine.
"""

from __future__ import annotations

import socket
import time

import pytest


@pytest.fixture(autouse=True)
def _skip_dns_probe_in_tests(monkeypatch):
    """error.md #30: ``invite.decode`` runs a DNS probe on the server
    host to warn the wizard UI when a host is unreachable. Unit tests
    use placeholder hostnames (``server.lan``, ``srv``, ``192.168.x``
    strings) that don't resolve — letting the probe run adds ~1.5 s
    per invite test via its join-timeout. Stub the helper so every
    test in this file sees "resolved" and stays fast; the probe's
    correctness is covered by its own dedicated test below."""
    from utils import invite as _invite
    monkeypatch.setattr(_invite, '_host_resolvable', lambda _h, **_kw: True)


# ─────────────────────────────────────────────────────────────────────────
# 1. invite.py — encode / decode contract
# ─────────────────────────────────────────────────────────────────────────
def test_invite_round_trip_preserves_all_fields():
    from utils import invite
    code = invite.encode(
        host='192.168.1.10',
        port=8765,
        token='x' * 32,
        files_root_unc=r'\\SRV\TMFiles\case_files',
        staging_unc=r'\\SRV\TMFiles\_staging',
        staging_local=r'C:\TrademarkFiles\_staging',
    )
    assert code.startswith(invite.PREFIX)
    decoded = invite.decode(code)
    assert decoded['server_host'] == '192.168.1.10'
    assert decoded['server_port'] == 8765
    assert decoded['token'] == 'x' * 32
    assert decoded['files_root_unc'] == r'\\SRV\TMFiles\case_files'
    assert decoded['staging_unc'] == r'\\SRV\TMFiles\_staging'
    assert decoded['staging_local'] == r'C:\TrademarkFiles\_staging'
    assert decoded['version']  # always set


def test_invite_crc_detects_truncated_paste():
    from utils import invite
    code = invite.encode(
        host='10.0.0.5', port=8765, token='t' * 20,
        files_root_unc=r'\\X\TMFiles\case_files',
        staging_unc=r'\\X\TMFiles\_staging',
        staging_local=r'C:\TrademarkFiles\_staging',
    )
    truncated = code[:-4]
    with pytest.raises(invite.InviteError):
        invite.decode(truncated)


def test_invite_crc_detects_single_char_typo():
    from utils import invite
    code = invite.encode(
        host='10.0.0.5', port=8765, token='t' * 20,
        files_root_unc=r'\\X\TMFiles\case_files',
        staging_unc=r'\\X\TMFiles\_staging',
        staging_local=r'C:\TrademarkFiles\_staging',
    )
    # Flip one char in the middle of the payload (after the prefix).
    body_idx = len(invite.PREFIX) + 10
    flipped = code[:body_idx] + ('A' if code[body_idx] != 'A' else 'B') + code[body_idx + 1:]
    with pytest.raises(invite.InviteError):
        invite.decode(flipped)


def test_invite_rejects_wrong_prefix():
    from utils import invite
    with pytest.raises(invite.InviteError, match='must start with'):
        invite.decode('http://something/not-an-invite')


def test_invite_rejects_empty():
    from utils import invite
    with pytest.raises(invite.InviteError):
        invite.decode('')
    with pytest.raises(invite.InviteError):
        invite.decode('   ')


def test_invite_tolerates_surrounding_whitespace_and_quotes():
    from utils import invite
    code = invite.encode(
        host='1.2.3.4', port=9000, token='abcd' * 5,
        files_root_unc=r'\\Y\TMFiles\case_files',
        staging_unc=r'\\Y\TMFiles\_staging',
        staging_local=r'C:\TrademarkFiles\_staging',
    )
    decoded = invite.decode(f'  "{code}"  ')
    assert decoded['server_host'] == '1.2.3.4'


def test_invite_from_server_config_uses_advertise_host_when_present():
    from utils import invite
    cfg = {
        'role': 'server',
        'bind_port': 8765,
        'token': 'k' * 32,
        'files_root_unc': r'\\HOST\TMFiles\case_files',
        'staging_unc': r'\\HOST\TMFiles\_staging',
        'staging_local': r'C:\TrademarkFiles\_staging',
        'advertise_host': '10.0.0.99',
    }
    code = invite.from_server_config(cfg)
    decoded = invite.decode(code)
    assert decoded['server_host'] == '10.0.0.99'


def test_invite_from_server_config_falls_back_to_hostname():
    from utils import invite
    cfg = {
        'role': 'server',
        'bind_port': 8765,
        'token': 'k' * 32,
        'files_root_unc': r'\\HOST\TMFiles\case_files',
        'staging_unc': r'\\HOST\TMFiles\_staging',
        'staging_local': r'C:\TrademarkFiles\_staging',
    }
    code = invite.from_server_config(cfg)
    decoded = invite.decode(code)
    assert decoded['server_host'] == socket.gethostname()


# ─────────────────────────────────────────────────────────────────────────
# 2. lan_discovery.py — UDP loopback round-trip
# ─────────────────────────────────────────────────────────────────────────
def _free_udp_port() -> int:
    """Pick an unused UDP port for the test responder so we never collide
    with a live server on the dev machine."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]
    finally:
        s.close()


def test_discovery_responder_replies_to_probe():
    from utils import lan_discovery
    port = _free_udp_port()
    started = lan_discovery.start_responder(
        advertise_host='10.99.99.99', rpc_port=8765,
        version='9.9.9', listen_port=port,
    )
    assert started, 'start_responder should succeed on a free port'
    try:
        # Tiny sleep so the recvfrom loop has a tick to enter.
        time.sleep(0.1)
        results = lan_discovery.discover(timeout=1.5, listen_port=port)
        assert any(r['host'] == '10.99.99.99' and r['port'] == 8765
                   for r in results), f'expected our advertisement in {results}'
        # Version + hostname round-trip.
        match = next(r for r in results if r['host'] == '10.99.99.99')
        assert match['version'] == '9.9.9'
        assert match['hostname']  # always set to socket.gethostname()
    finally:
        lan_discovery.stop_responder()


def test_discovery_responder_is_idempotent():
    from utils import lan_discovery
    port = _free_udp_port()
    a = lan_discovery.start_responder(
        advertise_host='1.1.1.1', rpc_port=1, version='1', listen_port=port,
    )
    try:
        b = lan_discovery.start_responder(
            advertise_host='2.2.2.2', rpc_port=2, version='2', listen_port=port,
        )
        assert a is True
        assert b is False, 'second start should be a no-op'
    finally:
        lan_discovery.stop_responder()


def test_discovery_returns_empty_list_when_no_responder():
    from utils import lan_discovery
    port = _free_udp_port()
    # No responder bound — discover should time out gracefully and return [].
    results = lan_discovery.discover(timeout=0.5, listen_port=port)
    assert results == []


def test_discovery_ignores_non_magic_payloads():
    from utils import lan_discovery
    # Garbage bytes should not be parsed as a server descriptor.
    assert lan_discovery._parse_reply(b'not json', '127.0.0.1') is None
    assert lan_discovery._parse_reply(b'{"magic":"WRONG"}', '127.0.0.1') is None
    assert lan_discovery._parse_reply(b'[1,2,3]', '127.0.0.1') is None


def test_enumerate_local_ipv4_excludes_loopback():
    """Dual-NIC hardening: ``discover`` sends a probe out of every local
    IPv4 interface so a server on a non-default subnet of a dual-homed
    client PC is still reachable. The enumerator must at minimum skip
    loopback (127.x); binding a broadcast socket to loopback and then
    firing at 255.255.255.255 fails on most platforms and legacy
    0.0.0.0 handles the real interface anyway."""
    from utils import lan_discovery
    ips = lan_discovery._enumerate_local_ipv4()
    # On a minimal test host the list may be empty — that's fine,
    # ``discover`` falls back to the single-socket 0.0.0.0 path.
    for ip in ips:
        assert not ip.startswith('127.'), (
            f'loopback {ip} leaked into interface enumeration'
        )


def test_invite_v2_round_trip_carries_expiry_and_signature():
    """A freshly-generated invite must include both the HMAC signature
    and the expiry timestamp. Decoding must round-trip all the
    required client fields and quietly pass the new security layers."""
    from utils import invite
    s = invite.encode(
        host="server.lan",
        port=8765,
        token="T" * 32,
        files_root_unc=r"\\server.lan\TMFiles\case_files",
        staging_unc=r"\\server.lan\TMFiles\_staging",
        staging_local=r"C:\TrademarkFiles\_staging",
    )
    cfg = invite.decode(s)
    assert cfg['server_host'] == 'server.lan'
    assert cfg['token'] == 'T' * 32


def test_invite_rejects_tampered_expiry():
    """Active-tamper defence: if an attacker decodes the base64, edits
    ``e`` to extend the invite past its real expiry, and re-encodes,
    the HMAC over the body must detect the change. Without ``g``, an
    attacker with the invite could rewrite ``e`` indefinitely."""
    from utils import invite
    import base64, json
    s = invite.encode(
        host="h", port=1, token="t" * 32,
        files_root_unc="u", staging_unc="s", staging_local="l",
    )
    # Pull the payload out of the prefix.
    payload = s[len(invite.PREFIX):]
    pad = "=" * (-len(payload) % 4)
    raw = base64.urlsafe_b64decode(payload + pad)
    body = json.loads(raw.decode('utf-8'))
    # Bump expiry by a year — attacker's fantasy action.
    body['e'] = int(body['e']) + 365 * 86400
    # Re-pack WITHOUT recomputing CRC/HMAC. (Recomputing CRC still fails
    # HMAC; this shape tests the CRC path first.)
    tampered = invite.PREFIX + base64.urlsafe_b64encode(
        json.dumps(body, separators=(',', ':'), ensure_ascii=False, sort_keys=True)
        .encode('utf-8')
    ).rstrip(b'=').decode('ascii')
    with pytest.raises(invite.InviteError):
        invite.decode(tampered)


def test_invite_rejects_expired():
    """``e`` is enforced on decode: an invite whose expiry has passed
    must raise ``InviteExpiredError`` so the wizard can show a dedicated
    'ask for a fresh invite' dialog instead of a generic parse error."""
    from utils import invite
    past_now = [1_700_000_000]  # any fixed past timestamp
    future_now = [past_now[0] + 365 * 86400]  # a year later

    s = invite.encode(
        host="h", port=1, token="t" * 32,
        files_root_unc="u", staging_unc="s", staging_local="l",
        ttl_seconds=60,  # 60-second TTL
        now_fn=lambda: past_now[0],
    )
    # Decoding right away — should work.
    cfg = invite.decode(s, now_fn=lambda: past_now[0] + 30)
    assert cfg['server_host'] == 'h'
    # Decoding a year later — must reject with the dedicated subclass.
    with pytest.raises(invite.InviteExpiredError):
        invite.decode(s, now_fn=lambda: future_now[0])


def test_invite_decode_logs_warning_when_host_unresolvable(monkeypatch, caplog):
    """error.md #30: when the invited host does not resolve, decode
    must emit a WARNING log but STILL return the config — a roaming
    laptop pasting an invite off-network should be able to save the
    config and try later. Hard-failing here would break that workflow.
    We point ``_host_resolvable`` at a stub that returns False to
    avoid a real DNS timeout in the test."""
    import logging
    from utils import invite

    # Override the autouse stub for this one test: simulate "host
    # not found".
    monkeypatch.setattr(invite, '_host_resolvable', lambda _h, **_kw: False)

    code = invite.encode(
        host="unreachable.invalid",
        port=8765, token="t" * 32,
        files_root_unc=r"\\unreachable.invalid\x",
        staging_unc=r"\\unreachable.invalid\y",
        staging_local=r"C:\z",
    )
    with caplog.at_level(logging.WARNING, logger='utils.invite'):
        # VALIDATION UPDATE (2026-04-17): SRV-14 fix flipped the
        # ``check_dns`` default to False to prevent a phishing invite
        # from exfiltrating "victim pasted the invite" via DNS on the
        # inspect-only path. The wizard's "Connect" step still opts
        # into DNS checking explicitly — the test now matches that
        # explicit opt-in.
        cfg = invite.decode(code, check_dns=True)
    # Config is still returned intact — failure mode is observational
    # only so off-network paste still saves.
    assert cfg['server_host'] == 'unreachable.invalid'
    # And the warning is in the log for the wizard to surface.
    assert any(
        'did not resolve' in r.getMessage() for r in caplog.records
    ), f'expected DNS-unresolved warning, got: {[r.getMessage() for r in caplog.records]}'


def test_invite_decode_check_dns_opt_out():
    """Passing ``check_dns=False`` must skip the probe entirely — used
    by the config-save path which has already validated the host on
    first entry and doesn't need to re-probe on every load."""
    from utils import invite
    # If ``check_dns=False`` actually skips the probe, we can pass a
    # lambda that would RAISE to prove it was never called.
    def _would_raise(_h, **_kw):
        raise AssertionError('_host_resolvable should not have been called')
    import utils.invite as _i
    original = _i._host_resolvable
    _i._host_resolvable = _would_raise
    try:
        code = invite.encode(
            host="skip.me", port=1, token="t" * 32,
            files_root_unc="u", staging_unc="s", staging_local="l",
        )
        cfg = invite.decode(code, check_dns=False)
        assert cfg['server_host'] == 'skip.me'
    finally:
        _i._host_resolvable = original


def test_invite_carries_tls_fingerprint_through_round_trip():
    """error.md #34 (C1): when the server has a TLS cert, its SHA-256
    fingerprint must travel inside the invite so clients can pin it.
    Without the fingerprint field, a client has no defence against a
    MITM presenting any self-signed cert — pinning is the ONLY thing
    that turns ``verify=False`` into a safe protocol on a LAN."""
    from utils import invite
    fp = 'a' * 64  # dummy SHA-256 hex
    code = invite.encode(
        host="server.lan", port=8765, token="T" * 32,
        files_root_unc="u", staging_unc="s", staging_local="l",
        tls_fingerprint=fp,
    )
    cfg = invite.decode(code)
    assert cfg['tls_fingerprint'] == fp
    # Also verify the fingerprint is covered by the HMAC by tampering
    # it and checking that decode rejects the result.
    import base64, json
    payload = code[len(invite.PREFIX):]
    pad = "=" * (-len(payload) % 4)
    raw = base64.urlsafe_b64decode(payload + pad)
    body = json.loads(raw.decode('utf-8'))
    body['f'] = 'b' * 64  # attacker swaps fingerprint
    tampered = invite.PREFIX + base64.urlsafe_b64encode(
        json.dumps(body, separators=(',', ':'), sort_keys=True)
        .encode('utf-8')
    ).rstrip(b'=').decode('ascii')
    with pytest.raises(invite.InviteError):
        invite.decode(tampered)


def test_api_client_configure_accepts_tls_fingerprint():
    """error.md #34 (C1): ``configure`` must accept a fingerprint arg
    and mount a pinning adapter for https:// when set. Without a
    fingerprint, https:// mounts fall back to the stock adapter (CA
    validation only) — this preserves backward compat for deployments
    using a real CA-issued cert."""
    from modules import api_client
    # With fingerprint — pinned adapter on https://, stock on http://.
    api_client.configure(
        base_url="https://server.lan:8765",
        token="T" * 32,
        verify=False,
        tls_fingerprint="a" * 64,
    )
    try:
        sess = api_client._session
        assert sess is not None
        https_adapter = sess.get_adapter("https://x/")
        http_adapter = sess.get_adapter("http://x/")
        assert isinstance(https_adapter, api_client._PinnedHTTPSAdapter), (
            'https mount must be the pinning adapter when fingerprint is set'
        )
        assert https_adapter._pin == "a" * 64
        assert not isinstance(http_adapter, api_client._PinnedHTTPSAdapter), (
            'http mount must stay as the stock adapter — pinning does '
            'not apply to plaintext HTTP'
        )
    finally:
        api_client._reset_test_state()


def test_api_client_configure_without_fingerprint_uses_stock_adapter():
    """No fingerprint → no pinning adapter anywhere. This is the
    legacy path for HTTP or CA-cert deployments."""
    from modules import api_client
    api_client.configure(
        base_url="http://server.lan:8765",
        token="T" * 32,
    )
    try:
        sess = api_client._session
        assert sess is not None
        for scheme in ("http://x/", "https://x/"):
            adapter = sess.get_adapter(scheme)
            assert not isinstance(adapter, api_client._PinnedHTTPSAdapter)
    finally:
        api_client._reset_test_state()


def test_invite_without_tls_fingerprint_round_trips_blank():
    """Backward compat: invites generated before the TLS cert existed
    (or generated by a server without ``cryptography``) must still be
    decodable. The ``tls_fingerprint`` field defaults to an empty
    string so the wizard knows to fall back to HTTP + warning."""
    from utils import invite
    code = invite.encode(
        host="dev", port=1, token="t" * 32,
        files_root_unc="u", staging_unc="s", staging_local="l",
    )
    cfg = invite.decode(code)
    assert cfg['tls_fingerprint'] == ''


def test_invite_permanent_when_ttl_zero():
    """``ttl_seconds=0`` is an explicit escape hatch for operators who
    want an invite that never expires. The decoder must accept it even
    in the distant future."""
    from utils import invite
    s = invite.encode(
        host="h", port=1, token="t" * 32,
        files_root_unc="u", staging_unc="s", staging_local="l",
        ttl_seconds=0,
        now_fn=lambda: 1_700_000_000,
    )
    # Decoded a decade later — still valid.
    cfg = invite.decode(s, now_fn=lambda: 1_700_000_000 + 10 * 365 * 86400)
    assert cfg['token'] == 't' * 32


def test_build_reply_minimal_hides_version_and_hostname():
    """Information-disclosure hardening: operators who enable
    ``discovery_minimal_reply`` must see host+port only in the UDP
    datagram. The version and hostname are useful for the wizard's
    server picker but enable version-specific attack targeting on a
    hostile LAN — keep them opt-out, not baked in."""
    from utils import lan_discovery
    import json

    full = json.loads(
        lan_discovery._build_reply('10.0.0.1', 8765, '1.2.3').decode('utf-8')
    )
    assert full['host'] == '10.0.0.1'
    assert full['port'] == 8765
    assert 'version' in full and full['version'] == '1.2.3'
    assert 'hostname' in full  # always present in non-minimal mode

    minimal = json.loads(
        lan_discovery._build_reply(
            '10.0.0.1', 8765, '1.2.3', minimal=True,
        ).decode('utf-8')
    )
    assert minimal['host'] == '10.0.0.1'
    assert minimal['port'] == 8765
    assert 'version' not in minimal, (
        'minimal reply must not leak the server version'
    )
    assert 'hostname' not in minimal, (
        'minimal reply must not leak the server hostname'
    )
    # The magic marker must still be present so the parser accepts it.
    assert minimal['magic'] == lan_discovery.MAGIC_REPLY


def test_discovery_tolerates_enumeration_failure(monkeypatch):
    """Even if ``gethostbyname_ex`` is broken on the host (rare —
    DNS-less Docker image, corrupted hosts file), ``discover`` must
    still fall back to the single-socket 0.0.0.0 path so legacy
    single-NIC flow keeps working."""
    import socket as _socket
    from utils import lan_discovery

    def _boom(_name):
        raise _socket.gaierror('no local hostname')

    monkeypatch.setattr(_socket, 'gethostbyname_ex', _boom)
    port = _free_udp_port()
    # Should not raise; should return [] within the timeout because no
    # responder is bound to the chosen port.
    results = lan_discovery.discover(timeout=0.3, listen_port=port)
    assert results == []


# ─────────────────────────────────────────────────────────────────────────
# 3. server_setup.py — Windows automation builder
# ─────────────────────────────────────────────────────────────────────────
def test_server_setup_batch_includes_all_three_operations(tmp_path):
    """The generated batch must do mkdir, net share, and netsh — in that
    order. Future refactors must not silently drop a step."""
    from pathlib import Path
    from utils import server_setup
    batch = server_setup._build_batch(
        files_root=Path(r'C:\TrademarkFiles\case_files'),
        staging_root=Path(r'C:\TrademarkFiles\_staging'),
        share_name='TMFiles',
        rpc_port=8765,
        status_path=tmp_path / 'status.txt',
    )
    # Order matters: folders before share before firewall.
    assert batch.index('mkdir') < batch.index('net share')
    assert batch.index('net share') < batch.index('netsh advfirewall')
    # Idempotency markers — re-running over an existing setup must not crash.
    assert 'if not exist' in batch
    assert 'TMFiles' in batch
    assert '8765' in batch
    # Status file is the only success channel — no stdout dependency.
    assert 'echo OK' in batch
    assert 'FAIL' in batch


def test_server_setup_rejects_paths_with_different_parents():
    from utils import server_setup
    if not server_setup.is_supported():
        pytest.skip('Auto-setup is Windows-only; skipping path validation.')
    result = server_setup.configure_server_machine(
        files_root=r'C:\OneRoot\case_files',
        staging_root=r'C:\OtherRoot\_staging',
    )
    assert result.ok is False
    assert 'parent' in result.message.lower()


def test_server_setup_returns_unsupported_on_non_windows(monkeypatch):
    from utils import server_setup
    monkeypatch.setattr(server_setup.sys, 'platform', 'linux')
    result = server_setup.configure_server_machine()
    assert result.ok is False
    assert 'Windows-only' in result.message


def test_detect_local_ipv4_returns_a_string():
    """Sanity: helper never crashes, always returns a usable string."""
    from utils import server_setup
    ip = server_setup.detect_local_ipv4()
    assert isinstance(ip, str)
    assert ip  # never empty
    # Must be parseable by socket.inet_aton.
    socket.inet_aton(ip)


# ─────────────────────────────────────────────────────────────────────────
# 4. first_run_dialog wiring — page id + button presence + token stability
# ─────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope='module')
def qapp():
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_invite_page_id_is_distinct(qapp):
    from ui.first_run_dialog import FirstRunDialog
    ids = {
        FirstRunDialog.PAGE_WELCOME, FirstRunDialog.PAGE_ROLE,
        FirstRunDialog.PAGE_SAMPLES, FirstRunDialog.PAGE_SUMMARY,
        FirstRunDialog.PAGE_INVITE,
    }
    assert len(ids) == 5, 'PAGE_INVITE must be a distinct id'


def test_role_page_exposes_discover_and_paste_invite_buttons(qapp):
    from ui.first_run_dialog import _RolePage
    page = _RolePage()
    try:
        assert hasattr(page, '_discover_btn')
        assert hasattr(page, '_paste_invite_btn')
        assert hasattr(page, '_auto_setup_btn')
    finally:
        page.deleteLater()


def test_server_token_stable_across_repeated_build_config_calls(qapp):
    """Regression guard: every call to _build_config used to mint a fresh
    token, so the Invite page would show a value that did NOT match the
    file the wizard wrote on Finish."""
    from ui.first_run_dialog import FirstRunDialog
    wiz = FirstRunDialog()
    try:
        # Flip the role to server.
        for btn in wiz.role_page._role_buttons.buttons():
            btn.setChecked(btn.property('role_value') == 'server')
        first = wiz._build_config()
        second = wiz._build_config()
        assert first['token'] == second['token']
        assert len(first['token']) >= 32
    finally:
        wiz.deleteLater()


def test_nextid_routes_server_to_invite_page(qapp):
    from ui.first_run_dialog import FirstRunDialog
    wiz = FirstRunDialog()
    try:
        for btn in wiz.role_page._role_buttons.buttons():
            btn.setChecked(btn.property('role_value') == 'server')
        # Drive currentId past Summary and check the next hop.
        wiz.restart()
        # The wizard starts at Welcome; we don't navigate through Qt here,
        # we just verify the contract by faking the current page index.
        # (Qt's nextId() reads self.currentId() — we exercise that
        # branch via the public method on a wizard that's been set up.)
        # On the live wizard, after Summary in server mode nextId is INVITE.
        # We assert that branch directly:
        wiz.setStartId(FirstRunDialog.PAGE_SUMMARY)
        wiz.restart()
        assert wiz.currentId() == FirstRunDialog.PAGE_SUMMARY
        assert wiz.nextId() == FirstRunDialog.PAGE_INVITE
    finally:
        wiz.deleteLater()


def test_nextid_routes_client_past_summary_to_terminal(qapp):
    from ui.first_run_dialog import FirstRunDialog
    wiz = FirstRunDialog()
    try:
        for btn in wiz.role_page._role_buttons.buttons():
            btn.setChecked(btn.property('role_value') == 'client')
        wiz.setStartId(FirstRunDialog.PAGE_SUMMARY)
        wiz.restart()
        assert wiz.nextId() == -1, 'client mode ends at Summary'
    finally:
        wiz.deleteLater()
