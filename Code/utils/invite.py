"""utils/invite.py
============================================================================
Invite codes — encode/decode the minimum data a client needs to connect to
a TrademarkMonitor server into a single copy-paste-able string.

Format:
    tradem://v1/<base64-urlsafe-without-padding>

Body is a small JSON object with single-letter keys to keep the encoded
string short:
    h  : server host (IP or hostname)
    p  : server port
    t  : shared bearer token
    u  : files_root_unc (\\\\SERVER\\TMFiles\\case_files)
    s  : staging_unc    (\\\\SERVER\\TMFiles\\_staging)
    l  : staging_local  (server-side absolute path)
    v  : APP_VERSION at the time of generation
    e  : (v2+) expiry, unix seconds — decode rejects after this instant
    g  : (v2+) HMAC-SHA256(t, canonical-json(body without g/c)) hex
    c  : CRC32 of the whole body (minus ``c`` itself) in hex

Layers:
    * ``c`` (CRC32) catches paste typos — the classic case where a user
      drops a character from the end of the URL.
    * ``g`` (HMAC) catches active tampering. The key IS the token being
      shipped in the same invite, so this is not a "trusted third-party
      signature" — an attacker who possesses the invite can re-sign at
      will. What the HMAC does defend against: partial mutation where
      the token stayed visible but other fields (notably ``e``) were
      edited without the editor knowing the token bytes.
    * ``e`` (expiry) bounds the blast-radius of a leaked invite so a
      contractor who left the company 18 months ago cannot rejoin on
      the strength of their old email archive.

Designed for human copy-paste between PCs on the same office LAN. NOT a
secret-sharing channel — anyone who reads the invite can join the server,
exactly like the underlying token.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import time
from typing import Any

from utils.app_config import APP_VERSION

logger = logging.getLogger(__name__)

PREFIX: str = "tradem://v1/"

# F-25 fix (2026-04-19) — invite signature-strip workaround.
#
# Pre-fix: a v1 invite without an HMAC field ``g`` was accepted with a
# warning. An attacker could trivially strip ``g`` from any captured
# invite, recompute the CRC, and re-submit a tampered envelope (e.g.
# extending ``e`` indefinitely or rebinding ``f`` to a fingerprint they
# control). The workaround enforces the HMAC requirement after a
# deprecation period: existing legacy invites keep working until
# 2026-05-01, after which any v1 invite without ``g`` is rejected.
#
# This is a temporary mitigation for the F-25 attack vector. The
# permanent fix (P3-B / invite v2 with ed25519 server-signed payloads)
# is scheduled as a separate release ~3 months later — see PLANS_v2.md
# §P3-B for the design.
#
# The constant is module-level so tests can monkey-patch it to exercise
# both the pre-deprecation (warning-only) and post-deprecation (raise)
# branches without waiting for the wall-clock to roll past the date.
import datetime as _dt
F25_ENFORCE_HMAC_AFTER: _dt.datetime = _dt.datetime(
    2026, 5, 1, tzinfo=_dt.timezone.utc,
)

REQUIRED_KEYS: tuple[str, ...] = ("h", "p", "t", "u", "s", "l")

# Default lifetime for freshly-generated invites. 30 days is comfortably
# longer than any reasonable onboarding window yet short enough that a
# leaked invite from an archived email does not remain usable forever.
# Operators who need longer / shorter lifetimes can pass ``ttl_seconds``
# explicitly to ``encode()``.
DEFAULT_TTL_SECONDS: int = 30 * 24 * 60 * 60


class InviteError(ValueError):
    """Raised when an invite string is malformed, truncated, or fails CRC."""


class InviteExpiredError(InviteError):
    """Raised when an invite's ``e`` (expiry) field is in the past.

    Kept as a distinct subclass so the wizard UI can tell the user
    "ask for a fresh invite" with certainty, rather than the generic
    "something wrong with this code" message.
    """


def _canonical_body(body: dict[str, Any]) -> bytes:
    """JSON serialization used for both CRC and HMAC inputs.

    Keys are sorted so encode/decode see the same byte sequence
    regardless of dict insertion order. ``ensure_ascii=False`` keeps
    non-ASCII hostnames compact on the wire.
    """
    return json.dumps(
        body, separators=(",", ":"), ensure_ascii=False, sort_keys=True,
    ).encode("utf-8")


def _invite_mac(token: str, canonical: bytes) -> str:
    """HMAC-SHA256 of canonical payload, keyed by the token.

    Uses hex output so the result embeds cleanly in JSON without extra
    escaping. The token is the shared secret; see the module docstring
    for the threat-model caveats.
    """
    return hmac.new(
        token.encode("utf-8"),
        canonical,
        hashlib.sha256,
    ).hexdigest()


def _host_resolvable(host: str, *, timeout: float = 1.5) -> bool:
    """Return True if ``host`` currently resolves to an IP address.

    error.md #30: a failed ``gethostbyname`` can indicate (a) the
    server is renamed, (b) DNS / WINS is unavailable, (c) the client
    is offline. None of those should BLOCK invite decode — a roaming
    laptop pasting an invite at home before rejoining the office LAN
    is a common workflow — but the wizard UI benefits from a heads-up
    so the user isn't surprised by an opaque ``ConnectionRefusedError``
    on the next page.

    The timeout is short by design: if resolution takes longer than
    ~1.5 s the user is going to experience a hang at connect time
    anyway, so we prefer to return False here and let the UI surface
    the message up front rather than stall the wizard.
    """
    import socket
    import threading
    # ``socket.gethostbyname`` has no built-in timeout on Windows.
    # Run it in a daemon thread with a join-deadline so a stuck DNS
    # server can't freeze the wizard.
    result = {'resolved': False}

    def _probe():
        try:
            socket.gethostbyname(host)
            result['resolved'] = True
        except (socket.gaierror, OSError):
            result['resolved'] = False

    t = threading.Thread(target=_probe, daemon=True)
    t.start()
    t.join(timeout)
    # If the thread is still running past the deadline, treat as
    # unresolved. The OS will eventually time out and collect the
    # thread; blocking the UI longer is worse than returning False.
    return result['resolved'] and not t.is_alive()


def encode(
    *,
    host: str,
    port: int,
    token: str,
    files_root_unc: str,
    staging_unc: str,
    staging_local: str,
    version: str | None = None,
    ttl_seconds: int | None = None,
    tls_fingerprint: str | None = None,
    now_fn=time.time,
) -> str:
    """Build an invite string from the server's connection details.

    ``ttl_seconds=None`` applies :data:`DEFAULT_TTL_SECONDS`; pass a
    positive int to override, or ``0`` for an invite that never
    expires (the permanent-invite escape hatch — not recommended for
    real deployments). ``now_fn`` is injectable for deterministic
    tests; production callers use the default ``time.time``.
    """
    # Build the stable payload first. Signing / CRC / encoding layers
    # are applied in a fixed order so the decoder can unwind them
    # deterministically:
    #   body  →  +e (expiry)  →  +g (HMAC)  →  +c (CRC)  →  base64
    body: dict[str, Any] = {
        "h": host,
        "p": int(port),
        "t": token,
        "u": files_root_unc,
        "s": staging_unc,
        "l": staging_local,
        "v": version or APP_VERSION,
    }
    _ttl = DEFAULT_TTL_SECONDS if ttl_seconds is None else int(ttl_seconds)
    if _ttl > 0:
        body["e"] = int(now_fn()) + _ttl
    # error.md #34 (C1): embed the server's TLS cert fingerprint so
    # the client can pin it — self-signed certs cannot be validated
    # by a CA chain, but the fingerprint in the invite is a shared
    # secret (anyone holding the invite was given the cert's identity
    # by the admin). An attacker on the LAN that MITMs the TCP stream
    # would present a different cert whose fingerprint won't match,
    # and the client refuses the connection.
    if tls_fingerprint:
        body["f"] = str(tls_fingerprint)
    # HMAC over the canonical pre-sig body — i.e. everything we want
    # the signature to bind, including ``e`` and ``f``. ``g`` and ``c``
    # are explicitly excluded because the signature is ``g`` itself
    # and the CRC wraps the whole outer shape.
    body["g"] = _invite_mac(token, _canonical_body(body))
    # CRC32 over the body including ``g`` — catches paste truncation
    # that happens AFTER sig/exp are embedded. Exclude only ``c`` so
    # the decoder can re-compute an identical value.
    raw_for_crc = _canonical_body(body)
    crc = binascii.crc32(raw_for_crc) & 0xFFFFFFFF
    body["c"] = f"{crc:08x}"
    raw_with_crc = _canonical_body(body)
    encoded = base64.urlsafe_b64encode(raw_with_crc).rstrip(b"=").decode("ascii")
    return PREFIX + encoded


# ─────────────────────────────────────────────────────────────────────
# INV-01 FIX (2026-04-17): simple sliding-window rate limiter on the
# decode path. The function is invoked from UI paste events; an attacker
# who can feed the paste buffer (browser autofill from a hostile page,
# clipboard hijacker) could otherwise burn through thousands of decode
# attempts per minute — each potentially firing a DNS resolve (if the
# caller opted in with ``check_dns=True``) and a full HMAC verify. The
# limiter accepts a generous burst and a sustained rate appropriate
# for a human pasting codes; callers exceeding both raise
# ``InviteRateLimitError`` which the UI can render as "Too many
# attempts — wait a minute and try again."
# ─────────────────────────────────────────────────────────────────────
import threading as _inv_threading
_decode_attempts: list[float] = []  # timestamps
_decode_attempts_lock: _inv_threading.Lock = _inv_threading.Lock()
_INVITE_RATE_WINDOW_SECONDS: float = 60.0
_INVITE_RATE_MAX_PER_WINDOW: int = 30


class InviteRateLimitError(Exception):
    """Raised when too many decode() attempts happen in the rate window."""


def _rate_limit_decode(now: float) -> None:
    """Record a decode attempt and raise if the window quota is full.

    The check-and-append is atomic under ``_decode_attempts_lock``.
    """
    with _decode_attempts_lock:
        # Drop old entries so the list stays bounded.
        cutoff = now - _INVITE_RATE_WINDOW_SECONDS
        if _decode_attempts and _decode_attempts[0] < cutoff:
            # Fast path: trim from the front. List operations are O(n)
            # but n is bounded by the rate cap so this is cheap.
            _decode_attempts[:] = [t for t in _decode_attempts if t >= cutoff]
        if len(_decode_attempts) >= _INVITE_RATE_MAX_PER_WINDOW:
            raise InviteRateLimitError(
                f"Too many invite decode attempts "
                f"({len(_decode_attempts)} in the last "
                f"{int(_INVITE_RATE_WINDOW_SECONDS)}s). Wait a moment "
                f"and try again."
            )
        _decode_attempts.append(now)


def decode(
    invite: str,
    *,
    now_fn=time.time,
    check_dns: bool = False,
) -> dict[str, Any]:
    # SRV-14 FIX (2026-04-17): default ``check_dns`` to False so the
    # paste-path — the most common user interaction — does NOT fire a
    # DNS lookup against whatever host the invite names. A phishing
    # invite pointing at an attacker-controlled domain would otherwise
    # exfiltrate a confirmed-victim-hit signal the moment the user
    # pastes to inspect. Callers that actually need resolution (the
    # connection step of the wizard) must opt in explicitly with
    # ``check_dns=True``.
    """Parse an invite string into a client-config dict.

    Returns a dict with the long-form keys ``server_host``, ``server_port``,
    ``token``, ``files_root_unc``, ``staging_unc``, ``staging_local``,
    ``version`` so the caller can drop it straight into the wizard's
    client_config form.

    Validation layers applied in order:
      1. Prefix + base64 shape
      2. JSON is an object
      3. CRC32 (``c``) matches — catches paste truncation
      4. HMAC (``g``) matches — catches active tampering of ``e`` etc.
         (v2+ only; legacy invites without ``g`` log a warning and pass.)
      5. Expiry (``e``) is not in the past — raises ``InviteExpiredError``
         which the UI can handle with a dedicated "ask for a fresh
         invite" dialog. (Legacy invites without ``e`` pass.)
      6. Required fields are present.

    ``now_fn`` is injectable for deterministic tests; production
    callers use the default ``time.time``.
    """
    # INV-01 FIX (2026-04-17): rate-limit before ANY parsing so a
    # flood of malformed invites cannot bypass the quota by failing
    # early. The quota is applied to every call — including successful
    # ones — because a successful decode that fires ``check_dns=True``
    # still hits the network. Hard-coded quota is fine here: the UI
    # only issues decode() from a user-driven paste or wizard step.
    _rate_limit_decode(now_fn())
    s = (invite or "").strip()
    if not s:
        raise InviteError("Invite is empty.")
    # Tolerate users pasting with surrounding whitespace or quotes.
    s = s.strip().strip('"').strip("'")
    if not s.lower().startswith(PREFIX):
        raise InviteError(
            f"Invite must start with {PREFIX!r}. Got: {s[:24]!r}…"
        )
    payload = s[len(PREFIX):]
    # Re-pad to a multiple of 4 for base64.
    pad = "=" * (-len(payload) % 4)
    try:
        raw = base64.urlsafe_b64decode(payload + pad)
    except (binascii.Error, ValueError) as exc:
        raise InviteError(f"Invite payload is not valid base64: {exc}") from exc
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InviteError(f"Invite payload is not valid JSON: {exc}") from exc
    if not isinstance(body, dict):
        raise InviteError("Invite payload root must be an object.")

    # Layer 3: CRC32. ``c`` wraps the whole body including ``g``/``e``,
    # so we pop it FIRST and check against everything else.
    crc_provided = body.pop("c", None)
    if not isinstance(crc_provided, str):
        raise InviteError("Invite is missing checksum field 'c'.")
    crc_expected = f"{binascii.crc32(_canonical_body(body)) & 0xFFFFFFFF:08x}"
    if crc_provided.lower() != crc_expected:
        raise InviteError(
            "Invite checksum mismatch — the code was likely truncated or "
            "mistyped. Ask the server admin for a fresh copy."
        )

    # Layer 4: HMAC. Pop ``g``, re-compute over the remaining body, and
    # compare with constant-time equality. Legacy v1 invites don't
    # carry ``g`` — accept them but log a warning so the operator
    # knows an un-signed invite is in circulation.
    sig_provided = body.pop("g", None)
    if sig_provided is not None:
        token_field = body.get("t")
        if not isinstance(token_field, str) or not token_field:
            raise InviteError("Invite is missing token field 't'.")
        expected_sig = _invite_mac(token_field, _canonical_body(body))
        if not hmac.compare_digest(sig_provided, expected_sig):
            raise InviteError(
                "Invite signature is invalid — the code was altered "
                "after it was issued. Ask the server admin for a "
                "fresh copy."
            )
    else:
        # F-25 fix (2026-04-19): after the deprecation deadline, refuse
        # un-signed invites. Pre-fix: a warning + accept let an attacker
        # strip ``g`` from any captured invite and re-submit a tampered
        # envelope that the decoder still trusted.
        now_utc = _dt.datetime.now(tz=_dt.timezone.utc)
        if now_utc >= F25_ENFORCE_HMAC_AFTER:
            raise InviteError(
                f"Invite is missing required HMAC signature 'g'. v1 invites "
                f"without a signature have been deprecated since "
                f"{F25_ENFORCE_HMAC_AFTER.date().isoformat()} (F-25 security "
                f"hardening). Ask the server admin to re-issue the invite "
                f"with a current build."
            )
        # Pre-deprecation: warn + accept (legacy compatibility window).
        # F-25 patch (2026-04-19): include the dynamic countdown so
        # operators see the urgency growing as the deadline approaches.
        # Pre-patch: a fixed-date log line buried the lede — operators
        # auditing logs months before the deadline saw the same flat
        # warning as the day before, with no signal that "this stops
        # working in 2 days" deserved immediate action.
        days_remaining = max(0, (F25_ENFORCE_HMAC_AFTER - now_utc).days)
        urgency = (
            "URGENT — "
            if days_remaining <= 7
            else ""
        )
        logger.warning(
            "%sinvite.decode: legacy invite without HMAC signature "
            "accepted (F-25 backwards-compat window). Un-signed invites "
            "WILL be rejected after %s — %d day(s) remaining. Re-generate "
            "the invite on a current build before that date.",
            urgency,
            F25_ENFORCE_HMAC_AFTER.date().isoformat(),
            days_remaining,
        )

    # Layer 5: expiry. Reject hard-expired invites with a dedicated
    # subclass so the wizard can surface a pointed error dialog.
    exp_field = body.pop("e", None)
    if exp_field is not None:
        try:
            exp_ts = int(exp_field)
        except (TypeError, ValueError) as exc:
            raise InviteError(
                f"Invite expiry is not an integer: {exp_field!r}"
            ) from exc
        now = int(now_fn())
        if exp_ts < now:
            raise InviteExpiredError(
                f"Invite expired {(now - exp_ts) // 86400} day(s) ago. "
                "Ask the server admin for a fresh copy."
            )

    # Layer 6: required fields.
    missing = [k for k in REQUIRED_KEYS if k not in body]
    if missing:
        raise InviteError(f"Invite is missing required field(s): {missing}")
    try:
        port = int(body["p"])
    except (TypeError, ValueError) as exc:
        raise InviteError(f"Invite port is not an integer: {body.get('p')!r}") from exc

    # error.md #30 — L5: host resolution warning.
    # The invite embeds the server host (likely a NetBIOS name like
    # ``BRAI29``). If the server has been renamed or its DNS/WINS
    # record was never published, the wizard pastes the invite, the
    # client tries to connect, and the socket fails with a cryptic
    # ``ConnectionRefusedError``. A hostname-cannot-be-resolved
    # warning at decode time lets the wizard show an actionable
    # "host not found on the network" dialog BEFORE the user
    # continues through the setup pages. This is only a warning,
    # not an error: roaming laptops often paste invites at the
    # office and first connect from a cafe the next day, so the
    # decoded invite must still be usable even if DNS fails here.
    _host = str(body["h"]).strip()
    if check_dns:
        # Probe is opt-out so unit tests (which use fake hostnames like
        # ``srv`` or ``server.lan``) can suppress the 1.5 s per-invite
        # DNS timeout without altering their assertions. Production
        # callers (wizard paste, config repair) leave ``check_dns=True``
        # so users see the warning up front.
        if not _host_resolvable(_host):
            logger.warning(
                "invite.decode: server host %r did not resolve via "
                "DNS/WINS. The invite is still accepted — the user "
                "may be offline or on a different network — but the "
                "wizard should surface this so the user knows why "
                "the first connection attempt may fail.", _host,
            )

    return {
        "server_host": _host,
        "server_port": port,
        "token": str(body["t"]),
        "files_root_unc": str(body["u"]),
        "staging_unc": str(body["s"]),
        "staging_local": str(body["l"]),
        "version": str(body.get("v", "")),
        # error.md #34 (C1): TLS fingerprint for cert pinning. Empty
        # string when the server does not use TLS (dev / legacy).
        "tls_fingerprint": str(body.get("f", "")),
    }


def from_server_config(cfg: dict[str, Any]) -> str:
    """Convenience helper: build an invite from a loaded server-mode config.

    Picks the best host to advertise: an explicit ``advertise_host`` field
    if present, otherwise the system hostname (clients can resolve it via
    SMB / DNS). Callers that know the static LAN IP should pass it via
    ``advertise_host`` in app_config.json.

    error.md #34 (C1): if the config carries a ``tls_fingerprint`` (set
    by ``tls_cert.ensure_self_signed_cert``), embed it so every invite
    inherits cert pinning. Missing fingerprint → invite carries no
    ``f`` field and the client defaults to the legacy HTTP flow.
    """
    import socket
    host = cfg.get("advertise_host") or socket.gethostname()
    return encode(
        host=str(host),
        port=int(cfg.get("bind_port", 8765)),
        token=str(cfg.get("token", "")),
        files_root_unc=str(cfg.get("files_root_unc", "")),
        staging_unc=str(cfg.get("staging_unc", "")),
        staging_local=str(cfg.get("staging_local", "")),
        version=str(cfg.get("version", APP_VERSION)),
        tls_fingerprint=str(cfg.get("tls_fingerprint", "")) or None,
    )
