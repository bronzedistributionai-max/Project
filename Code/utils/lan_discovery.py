"""utils/lan_discovery.py
============================================================================
Zero-configuration LAN discovery so a fresh client PC can find the
TrademarkMonitor server PC without the user typing an IP address.

Mechanism (intentionally simple — no mDNS dependency):
    * Server side  : a daemon UDP socket bound to 0.0.0.0:8766 listens for
                     the magic discovery datagram and replies with a JSON
                     advertisement containing host + port + version +
                     hostname.
    * Client side  : ``discover()`` broadcasts the magic datagram to
                     255.255.255.255:8766 and collects every reply that
                     arrives within the timeout window.

The server replies with the *advertised* host (a configurable field, or
``socket.gethostname()`` as fallback) — NOT the bind_host, because
0.0.0.0 is meaningless to a remote client.

Security note: the discovery channel is unauthenticated. Anyone on the
LAN can learn the server's existence and version. The bearer token is
NOT sent in either direction — clients still have to obtain the token
out-of-band (invite code, IT email, etc.) before they can call /rpc.
The discovery channel is convenience, not authentication.
"""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from typing import Callable

DISCOVERY_PORT: int = 8766
MAGIC_REQUEST: bytes = b"TRADEM_DISCOVER_v1"
MAGIC_REPLY: str = "TRADEM_SERVER_v1"

logger = logging.getLogger(__name__)

_responder_thread: threading.Thread | None = None
_responder_socket: socket.socket | None = None
_responder_stop = threading.Event()


def _build_reply(
    advertise_host: str,
    port: int,
    version: str,
    *,
    minimal: bool = False,
) -> bytes:
    """Build the JSON datagram a server sends in response to a probe.

    When ``minimal=True`` the reply carries only host+port. The version
    and hostname fields — useful for the wizard UI but an information-
    disclosure risk on hostile networks (they enable version-specific
    attack targeting and OS fingerprinting) — are redacted. Operators
    who don't need wizard auto-discovery can enable this via
    ``discovery_minimal_reply: true`` in ``app_config.json``; the
    default (False) preserves the wizard experience.
    """
    body: dict = {
        "magic": MAGIC_REPLY,
        "host": advertise_host,
        "port": int(port),
    }
    if not minimal:
        body["version"] = version
        body["hostname"] = socket.gethostname()
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


def _parse_reply(raw: bytes, sender_ip: str) -> dict | None:
    """Parse one received datagram into a server descriptor (or None)."""
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(body, dict) or body.get("magic") != MAGIC_REPLY:
        return None
    host = str(body.get("host", "") or sender_ip).strip() or sender_ip
    try:
        port = int(body.get("port", 0))
    except (TypeError, ValueError):
        return None
    if not (1 <= port <= 65535):
        return None
    return {
        "host": host,
        "port": port,
        "version": str(body.get("version", "?")),
        "hostname": str(body.get("hostname", "")),
        "sender_ip": sender_ip,
    }


def start_responder(
    *,
    advertise_host: str,
    rpc_port: int,
    version: str,
    listen_port: int = DISCOVERY_PORT,
    minimal_reply: bool = False,
) -> bool:
    """Start a daemon thread that replies to discovery probes.

    Idempotent — calling twice is a no-op (returns False the second time).
    Returns True if the responder was started fresh, False if it was
    already running or the bind failed.

    ``minimal_reply=True`` omits the ``version`` and ``hostname`` fields
    from the UDP reply. Use this on deployments where the LAN has
    hostile or semi-trusted peers and the wizard's full auto-discovery
    convenience is not needed; manually-typed hosts still work.
    """
    global _responder_thread, _responder_socket
    if _responder_thread is not None and _responder_thread.is_alive():
        logger.debug("lan_discovery.start_responder: already running")
        return False
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # SRV-13 FIX (2026-04-17): on Windows, SO_REUSEADDR lets two
        # processes bind the same UDP port simultaneously and both
        # receive datagrams — a duplicate-discovery-responder footgun.
        # SO_EXCLUSIVEADDRUSE (0xFFFFFFFB) makes the bind exclusive.
        # On POSIX, the SO_REUSEADDR default is the correct behaviour
        # (same-port bind after clean close only).
        import sys as _sys
        if _sys.platform == "win32":
            # VALIDATION FIX (2026-04-17): SO_EXCLUSIVEADDRUSE is -5 as a
            # signed C int. Python's socket.setsockopt requires the int
            # value directly; using 0xFFFFFFFB (unsigned) overflows
            # Python's C-long conversion. Use the documented signed value.
            _SO_EXCLUSIVEADDRUSE = -5
            try:
                sock.setsockopt(
                    socket.SOL_SOCKET, _SO_EXCLUSIVEADDRUSE, 1,
                )
            except OSError:
                # Some Windows variants reject the option; fall back to
                # permissive REUSEADDR so the responder still starts.
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", listen_port))
        sock.settimeout(0.5)
    except OSError as exc:
        logger.warning(
            "lan_discovery: could not bind UDP %s — discovery disabled (%s)",
            listen_port, exc,
        )
        return False

    _responder_stop.clear()
    _responder_socket = sock

    # SRV-04 FIX (2026-04-17): per-source rate limit so the responder
    # cannot be weaponised as a UDP amplification reflector. A hostile
    # peer on the LAN forging source=victim-ip previously caused the
    # server to emit the ~150-byte reply for every 18-byte probe —
    # ~8× amplification. A 1 RPS bucket per source keeps legitimate
    # wizards working (they probe once per run) while any peer that
    # rotates spoofed source IPs is naturally capped.
    _PROBE_RPS = 1.0
    _PROBE_BURST = 3.0
    _PROBE_IDLE_EVICT = 300.0
    _probe_buckets: dict[str, tuple[float, float]] = {}

    def _allow_probe(src_ip: str, now: float) -> bool:
        # analysis/004 (2026-04-18): clamp the time delta to non-negative
        # before applying it to the bucket. ``time.monotonic()`` is
        # MOSTLY monotonic on Windows (QueryPerformanceCounter) but a
        # paused-then-resumed VM, a non-invariant TSC, or some
        # virtualised hypervisors can step the value backward by seconds
        # to minutes. Without the clamp, ``(now - last)`` becomes
        # negative, ``tokens`` shrinks instead of refilling, and the
        # bucket needs minutes to recover — exactly when operators are
        # most likely to be probing after the resume. Same shape on the
        # eviction filter so a backward step does not freeze eviction.
        # Evict stale buckets to bound memory under scan traffic.
        stale = [
            k for k, (_t, ts) in _probe_buckets.items()
            if max(0.0, now - ts) > _PROBE_IDLE_EVICT
        ]
        for k in stale:
            _probe_buckets.pop(k, None)
        tokens, last = _probe_buckets.get(src_ip, (_PROBE_BURST, now))
        delta = max(0.0, now - last)
        tokens = min(_PROBE_BURST, tokens + delta * _PROBE_RPS)
        if tokens < 1.0:
            _probe_buckets[src_ip] = (tokens, now)
            return False
        _probe_buckets[src_ip] = (tokens - 1.0, now)
        return True

    def _serve() -> None:
        reply = _build_reply(
            advertise_host, rpc_port, version, minimal=minimal_reply,
        )
        logger.info(
            "lan_discovery: responder up on UDP %s, advertising %s:%s v%s "
            "(minimal_reply=%s)",
            listen_port, advertise_host, rpc_port, version, minimal_reply,
        )
        import time as _tmod
        while not _responder_stop.is_set():
            try:
                data, addr = sock.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break
            if data.strip() != MAGIC_REQUEST:
                continue
            # SRV-04: throttle per source IP.
            _src_ip = addr[0] if addr else 'unknown'
            if not _allow_probe(_src_ip, _tmod.monotonic()):
                continue
            try:
                sock.sendto(reply, addr)
            except OSError as exc:
                logger.debug("lan_discovery: reply to %s failed: %s", addr, exc)
        try:
            sock.close()
        except Exception:
            pass
        logger.info("lan_discovery: responder stopped")

    thread = threading.Thread(target=_serve, name="lan-discovery-responder", daemon=True)
    thread.start()
    _responder_thread = thread
    return True


def stop_responder(timeout: float = 1.0) -> None:
    """Signal the responder thread to exit and join it."""
    global _responder_thread, _responder_socket
    _responder_stop.set()
    sock = _responder_socket
    if sock is not None:
        try:
            sock.close()
        except Exception:
            pass
        _responder_socket = None
    thread = _responder_thread
    if thread is not None:
        thread.join(timeout=timeout)
        _responder_thread = None


def _enumerate_local_ipv4() -> list[str]:
    """Return the non-loopback IPv4 addresses of the local host.

    Used by ``discover`` to send a probe out of EACH network interface.
    Without this, a dual-homed client PC only broadcasts on the default
    route's NIC and silently misses the server on the other subnet.

    Uses the stdlib only (no ``psutil`` / ``netifaces`` dependency).
    Failures here are non-fatal — the caller falls back to the classic
    single-socket 0.0.0.0 path, preserving legacy behaviour.
    """
    try:
        _hostname, _aliases, ips = socket.gethostbyname_ex(socket.gethostname())
    except (socket.gaierror, OSError) as exc:
        logger.debug("lan_discovery: gethostbyname_ex failed: %s", exc)
        return []
    return [ip for ip in ips if isinstance(ip, str) and not ip.startswith("127.")]


def discover(
    timeout: float = 2.0,
    listen_port: int = DISCOVERY_PORT,
    on_found: Callable[[dict], None] | None = None,
) -> list[dict]:
    """Broadcast a probe and collect every server reply within ``timeout``.

    Returns a list of server descriptors deduplicated by (host, port).
    ``on_found`` is invoked for each NEW descriptor as soon as it arrives
    so a UI can stream results instead of waiting for the full timeout.

    Multi-interface hardening: the probe is sent out of every local IPv4
    interface (default route + any extras). Responses are then received
    on the socket that originated the probe — one listen socket per
    send socket — so a server on a non-default subnet of a dual-homed
    client PC is no longer invisible. Legacy single-NIC behaviour is
    preserved verbatim when interface enumeration is unavailable.
    """
    sockets: list[socket.socket] = []

    def _arm_socket(bind_ip: str) -> None:
        """Create + bind a broadcast socket and fire the probe. Errors
        are logged at debug and the socket is discarded so the remaining
        interfaces still get a chance."""
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.settimeout(0.3)
            s.bind((bind_ip, 0))
            s.sendto(MAGIC_REQUEST, ("255.255.255.255", listen_port))
        except OSError as exc:
            logger.debug(
                "lan_discovery: bind/send via %s failed: %s", bind_ip, exc,
            )
            try:
                s.close()
            except Exception:
                pass
            return
        sockets.append(s)

    # Always include the default-route socket (0.0.0.0) — this matches
    # the legacy single-socket behaviour and is the path that works when
    # ``gethostbyname_ex`` returns nothing (test harness, isolated VM).
    _arm_socket("0.0.0.0")
    # And one per enumerated local IPv4 interface so dual-homed clients
    # reach both subnets. De-duplicated against 0.0.0.0 implicitly
    # because an explicit IP is never equal to the wildcard.
    for ip in _enumerate_local_ipv4():
        _arm_socket(ip)

    if not sockets:
        logger.warning(
            "lan_discovery.discover: every send failed — no NIC reachable",
        )
        return []

    found: dict[tuple[str, int], dict] = {}
    deadline = time.monotonic() + max(0.1, timeout)
    try:
        import select as _select
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                ready, _, _ = _select.select(sockets, [], [], min(0.3, remaining))
            except (OSError, ValueError):
                break
            if not ready:
                continue
            for s in ready:
                try:
                    data, addr = s.recvfrom(2048)
                except socket.timeout:
                    continue
                except OSError:
                    continue
                desc = _parse_reply(data, addr[0])
                if desc is None:
                    continue
                # F-012 (2026-04-24): include ``sender_ip`` in the dedup
                # key so a forged reply claiming the legitimate
                # server's ``(host, port)`` but originating from a
                # different source IP does NOT overwrite the genuine
                # reply under the same key. Pre-fix the key was just
                # ``(host, port)`` — whichever packet landed first won
                # silently, hiding the other row from the picker. With
                # ``sender_ip`` in the key, conflicting replies now
                # surface as two rows; the user can compare and pick
                # the correct one. Legitimate single-responder LANs
                # still collapse duplicates from the same sender
                # (identical three-tuple) so normal auto-discovery UX
                # is unchanged.
                key = (desc["host"], desc["port"], desc["sender_ip"])
                if key in found:
                    continue
                found[key] = desc
                if on_found is not None:
                    try:
                        on_found(desc)
                    except Exception:
                        logger.exception(
                            "lan_discovery: on_found callback failed",
                        )
    finally:
        for s in sockets:
            try:
                s.close()
            except Exception:
                pass
    return list(found.values())
