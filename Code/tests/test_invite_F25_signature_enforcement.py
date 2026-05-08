"""tests/test_invite_F25_signature_enforcement.py
============================================================================
F-25 (2026-04-19) regression tests for the invite signature-strip
workaround.

Pre-fix scenario: an attacker who captured a valid invite (e.g. by
intercepting an email containing a ``tradem://v1/...`` URL) could strip
the HMAC field ``g`` from the JSON body, recompute the CRC, and re-
submit the tampered envelope. The decoder accepted it with a WARNING
log line (invisible to non-technical users in production GUIs). The
attacker could then:
  * Extend ``e`` (expiry) indefinitely past the original window.
  * Rebind ``f`` (TLS fingerprint) to a cert they control, enabling
    a future MITM against the legitimate server.

Post-fix: after the F-25 deprecation deadline (2026-05-01 UTC), v1
invites without ``g`` are rejected with a clear ``InviteError``. Before
the deadline, the warning-log behaviour is preserved so existing
deployments have a transition window to re-issue invites.

The permanent fix (P3-B / invite v2 with server-signed payloads) is
scheduled as a separate release ~3 months later.
"""

from __future__ import annotations

import datetime as _dt
import json as _json
import base64 as _b64
import binascii

import pytest

from utils import invite


def _build_unsigned_v1_invite(host='1.2.3.4', port=8765, token='T' * 32) -> str:
    """Construct a v1 invite WITHOUT the ``g`` field — simulates either
    a legitimate pre-HMAC legacy invite OR an attacker-stripped envelope.

    Why hand-rolled (not via ``invite.encode``): ``encode`` always emits
    ``g`` for new invites. We need the no-``g`` shape to test the F-25
    enforcement branch directly.
    """
    body = {
        'v': 1,
        'h': host, 'p': port, 't': token,
        'u': r'\\HOST\TMFiles\case_files',  # files_root_unc
        's': r'\\HOST\TMFiles\_staging',     # staging_unc
        'l': r'C:\TrademarkFiles\_staging',  # staging_local
    }
    canonical = _json.dumps(body, separators=(',', ':'), sort_keys=True).encode()
    crc = f"{binascii.crc32(canonical) & 0xFFFFFFFF:08x}"
    body['c'] = crc
    payload = _b64.urlsafe_b64encode(
        _json.dumps(body, separators=(',', ':')).encode()
    ).decode().rstrip('=')
    return invite.PREFIX + payload


def test_F25_unsigned_invite_accepted_before_deprecation(monkeypatch, caplog):
    """F-25 backward-compat window: BEFORE the deadline, an un-signed
    invite is accepted with a WARNING. This protects existing deployments
    that pre-date the HMAC introduction — they have until the deadline
    to re-issue invites."""
    import logging

    # Fast-forward the deadline far into the future so "now" is before it.
    monkeypatch.setattr(
        invite, 'F25_ENFORCE_HMAC_AFTER',
        _dt.datetime(2099, 1, 1, tzinfo=_dt.timezone.utc),
    )

    code = _build_unsigned_v1_invite()
    with caplog.at_level(logging.WARNING):
        result = invite.decode(code)
    assert result['server_host'] == '1.2.3.4'
    # Warning must explain the deprecation so operators see the gap.
    warn_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert any('F-25' in m or 'rejected' in m.lower() for m in warn_msgs), (
        f'F-25 pre-deprecation: warning must mention upcoming rejection. '
        f'Captured: {warn_msgs}'
    )


def test_F25_unsigned_invite_rejected_after_deprecation(monkeypatch):
    """F-25 enforcement: AFTER the deadline, an un-signed invite is
    rejected with InviteError. This closes the signature-strip vector
    completely — an attacker who captures any v1 invite cannot strip
    ``g`` and resubmit, because the decoder demands the signature."""
    # Roll the deadline to the past so "now" is after it.
    monkeypatch.setattr(
        invite, 'F25_ENFORCE_HMAC_AFTER',
        _dt.datetime(2020, 1, 1, tzinfo=_dt.timezone.utc),
    )

    code = _build_unsigned_v1_invite()
    with pytest.raises(invite.InviteError, match='F-25'):
        invite.decode(code)


def test_F25_signed_invite_works_in_both_eras(monkeypatch):
    """F-25 boundary: a properly-signed invite must work BOTH before and
    after the deadline. Only the missing-``g`` path changes; legitimate
    invites are unaffected by the F-25 fix."""
    code = invite.encode(
        host='1.2.3.4', port=8765, token='T' * 32,
        files_root_unc=r'\\HOST\TMFiles\case_files',
        staging_unc=r'\\HOST\TMFiles\_staging',
        staging_local=r'C:\TrademarkFiles\_staging',
    )

    # Pre-deprecation: signed invite works.
    monkeypatch.setattr(
        invite, 'F25_ENFORCE_HMAC_AFTER',
        _dt.datetime(2099, 1, 1, tzinfo=_dt.timezone.utc),
    )
    decoded_pre = invite.decode(code)
    assert decoded_pre['server_host'] == '1.2.3.4'

    # Post-deprecation: signed invite STILL works (the fix only affects
    # un-signed invites; signed ones go through the same HMAC verify path).
    monkeypatch.setattr(
        invite, 'F25_ENFORCE_HMAC_AFTER',
        _dt.datetime(2020, 1, 1, tzinfo=_dt.timezone.utc),
    )
    decoded_post = invite.decode(code)
    assert decoded_post['server_host'] == '1.2.3.4'


def test_F25_tampered_signed_invite_rejected_in_both_eras(monkeypatch):
    """F-25 sanity: a signed-but-tampered invite (signature does not
    verify) is rejected regardless of deadline state. The HMAC check
    runs FIRST when ``g`` is present — F-25 only adds the missing-``g``
    rejection path."""
    code = invite.encode(
        host='1.2.3.4', port=8765, token='T' * 32,
        files_root_unc=r'\\HOST\TMFiles\case_files',
        staging_unc=r'\\HOST\TMFiles\_staging',
        staging_local=r'C:\TrademarkFiles\_staging',
    )
    # Flip a bit in the body — corrupts both CRC and HMAC.
    body_idx = len(invite.PREFIX) + 10
    tampered = code[:body_idx] + ('A' if code[body_idx] != 'A' else 'B') + code[body_idx + 1:]

    # Pre-deprecation rejects (CRC fails first, then HMAC if reached).
    monkeypatch.setattr(
        invite, 'F25_ENFORCE_HMAC_AFTER',
        _dt.datetime(2099, 1, 1, tzinfo=_dt.timezone.utc),
    )
    with pytest.raises(invite.InviteError):
        invite.decode(tampered)

    # Post-deprecation also rejects.
    monkeypatch.setattr(
        invite, 'F25_ENFORCE_HMAC_AFTER',
        _dt.datetime(2020, 1, 1, tzinfo=_dt.timezone.utc),
    )
    with pytest.raises(invite.InviteError):
        invite.decode(tampered)


def test_F25_deprecation_constant_is_module_level_and_documented():
    """F-25 contract: the deadline constant must live at module level
    (not inside decode) so tests + future migration scripts can read /
    monkeypatch it. Pin the shape so a refactor doesn't accidentally
    move it into a function-local scope."""
    assert hasattr(invite, 'F25_ENFORCE_HMAC_AFTER'), (
        'F-25 regressed: F25_ENFORCE_HMAC_AFTER constant is gone — tests + '
        'migration tooling cannot inspect or override the deadline.'
    )
    deadline = invite.F25_ENFORCE_HMAC_AFTER
    assert isinstance(deadline, _dt.datetime)
    assert deadline.tzinfo is not None, (
        'F-25: deadline must be tz-aware (UTC) so comparison against '
        'datetime.now(tz=UTC) is unambiguous across DST / locale changes.'
    )
