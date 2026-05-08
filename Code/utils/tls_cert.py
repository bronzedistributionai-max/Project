"""utils/tls_cert.py
============================================================================
Auto-generate a self-signed TLS certificate for server mode (error.md #34).

Threat model + design:

    * The server runs on a trusted LAN (BRAI29 in the target deployment).
    * Without TLS, the bearer token is visible to any host on that LAN
      via tcpdump. A single rogue device turns every authenticated RPC
      into a full credential compromise.
    * Full PKI (per-machine CA, renewal, revocation) is overkill for
      this deployment and would require ops expertise we do not want
      to demand of the end user.
    * Self-signed + fingerprint pinning is the sweet spot: the cert is
      unique to this server install, clients verify it by comparing
      the SHA-256 fingerprint embedded in the invite (or pinned once
      after the first successful connect).

This module owns:

    1. ``ensure_self_signed_cert()`` — idempotent: generates a cert
       once per server install, stored in %LOCALAPPDATA%/TrademarkMonitor/tls/.
       On subsequent launches the existing cert is re-used. Writes the
       absolute paths back into app_config.json under ``tls_cert_path``
       and ``tls_key_path`` so ``launcher._resolve_tls_paths`` picks
       them up on the next start.

    2. ``certificate_fingerprint(cert_path)`` — returns the SHA-256
       fingerprint as a lowercase hex string. Used by ``invite.py`` to
       embed the fingerprint so clients can pin it.

Falls back to "no TLS" (caller keeps HTTP) when the ``cryptography``
package is not installed. The launcher's existing non-loopback WARNING
then surfaces the risk. Both this module and ``secret_store`` share
the same cryptography dependency, so installing it once hardens both.
"""
from __future__ import annotations

import hashlib
import logging
import pathlib
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)


# ──── Availability check ─────────────────────────────────────────────
def is_available() -> bool:
    """True when the ``cryptography`` package is importable.

    Checked at call time so a post-install ``pip install cryptography``
    enables TLS on the next server restart without a build rebuild.
    """
    try:
        from cryptography import x509  # type: ignore  # noqa: F401
        from cryptography.hazmat.primitives import hashes, serialization  # type: ignore  # noqa: F401
        from cryptography.hazmat.primitives.asymmetric import rsa  # type: ignore  # noqa: F401
        return True
    except ImportError:
        return False


def _default_tls_dir() -> pathlib.Path:
    """Directory where the generated cert + key live. Per-user so a
    multi-tenant PC does not share certs across users — mirrors
    ``secret_store``'s DPAPI user-scope semantics."""
    from utils.helpers import BASE_DIR
    return BASE_DIR / "tls"


def _generate_cert_and_key(
    out_dir: pathlib.Path, *, advertise_host: str,
) -> tuple[pathlib.Path, pathlib.Path]:
    """Generate a fresh self-signed RSA-2048 cert valid for 10 years.

    The 10-year validity is intentionally long: renewal is operationally
    painful (admin has to regenerate invites so client pins match).
    The self-signed nature already precludes CA-driven revocation, so
    short validity would only create mandatory re-invite windows
    without improving security. When rotation is actually needed, the
    admin deletes the PEM files — the next launch generates fresh.

    Subject Alternative Names cover the advertise_host AND the
    hostname reported by the OS, so clients that connect via either
    (``BRAI29`` or ``192.168.1.10``) both pass TLS validation.
    """
    from cryptography import x509  # type: ignore
    from cryptography.hazmat.primitives import hashes, serialization  # type: ignore
    from cryptography.hazmat.primitives.asymmetric import rsa  # type: ignore
    from cryptography.x509.oid import NameOID  # type: ignore

    import socket
    hostname = socket.gethostname()

    # 2048-bit RSA is the floor for modern TLS stacks; 4096 is overkill
    # for a LAN workload and doubles the handshake cost.
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, advertise_host),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "TrademarkMonitor"),
    ])

    # ─────────────────────────────────────────────────────────────────
    # TLS-02 FIX (2026-04-17): lowercase DNS names BEFORE putting them
    # into SANs. DNS labels are case-insensitive per RFC 1035, but many
    # TLS clients (notably Java <=8 without ``-Dcom.sun.net.ssl.``
    # settings, some embedded stacks, older curl builds) compare SAN
    # entries byte-for-byte against the requested hostname. An invite
    # that advertises ``BRAI29`` and a client that types ``brai29``
    # would then hit "certificate host mismatch" despite the hostname
    # being identical. Normalising to lowercase here produces a cert
    # whose SAN always matches the lowercased hostname the TLS layer
    # resolves to at handshake time. We build the list here and the
    # downstream dedup (case-insensitive already) collapses duplicates.
    # ─────────────────────────────────────────────────────────────────
    _adv_lower = str(advertise_host).lower()
    _host_lower = str(hostname).lower()
    # SAN entries: support both hostname and 127.0.0.1 so the server
    # is also reachable from its own machine for diagnostics.
    san_entries: list = [
        x509.DNSName(_adv_lower),
        x509.DNSName(_host_lower),
        x509.DNSName("localhost"),
    ]
    # SRV-12 FIX (2026-04-17): if the advertise_host is an IP literal
    # (common in LAN deployments using the invite's "h" = "192.168.x.x"),
    # add an x509.IPAddress SAN. Without this, clients connecting by IP
    # fail TLS hostname validation even with fingerprint pinning — the
    # TLS stack validates hostname BEFORE consulting the pin. Also
    # advertise 127.0.0.1 so ``curl https://localhost:8765`` from the
    # server PC works for diagnostics.
    try:
        import ipaddress as _ipa
        try:
            _ip = _ipa.ip_address(advertise_host)
            san_entries.insert(0, x509.IPAddress(_ip))
        except ValueError:
            # advertise_host is a DNS name — already covered above.
            pass
        # Always include loopback IP for local diagnostics.
        try:
            san_entries.append(x509.IPAddress(_ipa.ip_address("127.0.0.1")))
        except ValueError:
            pass
    except Exception:
        pass
    # De-duplicate case-insensitively (Windows hostnames are not
    # case-sensitive; duplicate DNSName entries confuse some clients).
    seen: set[str] = set()
    unique_san: list = []
    for entry in san_entries:
        # IPAddress entries have .value as an IPv4Address/IPv6Address; cast to str.
        _ent_val = entry.value
        _key = str(_ent_val).lower()
        if _key in seen:
            continue
        seen.add(_key)
        unique_san.append(entry)

    now = datetime.now(tz=timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))  # clock-skew tolerance
        .not_valid_after(now + timedelta(days=365 * 10))
        .add_extension(
            x509.SubjectAlternativeName(unique_san), critical=False,
        )
        .add_extension(
            x509.BasicConstraints(ca=False, path_length=None), critical=True,
        )
        .sign(key, hashes.SHA256())
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    cert_path = out_dir / "server.crt"
    key_path = out_dir / "server.key"

    cert_pem = cert.public_bytes(encoding=serialization.Encoding.PEM)
    # Key stored unencrypted — the directory has user-scope ACLs, so
    # another user on the same machine can't read it. Adding a
    # passphrase would require uvicorn to be handed that passphrase,
    # which defeats the "transparent on restart" goal.
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    cert_path.write_bytes(cert_pem)
    key_path.write_bytes(key_pem)

    # Best-effort: restrict key permissions on POSIX. Windows ACLs
    # from the parent directory already cover the multi-user case.
    try:
        import os
        import stat
        os.chmod(key_path, stat.S_IRUSR | stat.S_IWUSR)  # 0600
    except Exception:
        pass

    # ─────────────────────────────────────────────────────────────────
    # TLS-01 FIX (2026-04-17): verify the freshly-written cert+key
    # are loadable BEFORE returning. Previously we returned the paths
    # blindly — if disk pressure caused the ``write_bytes`` to land a
    # truncated file (failed quota check midway, antivirus scan held
    # the inode, crash between the two write calls), uvicorn would
    # fail to start MUCH later with a cryptic "PEM data not found"
    # error far from the root cause. The load+read round-trip below
    # catches truncation, encoding corruption, or a key/cert mismatch
    # (theoretically impossible here since we generated both in this
    # function, but cheap insurance against future refactors).
    # ─────────────────────────────────────────────────────────────────
    try:
        _roundtrip_cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        _roundtrip_key = serialization.load_pem_private_key(
            key_path.read_bytes(), password=None,
        )
        # Confirm the key actually matches the cert's public key —
        # otherwise TLS handshakes fail with a very confusing error.
        if (
            _roundtrip_key.public_key().public_numbers()
            != _roundtrip_cert.public_key().public_numbers()
        ):
            raise RuntimeError(
                "generated key does not match generated cert's public key "
                "— this indicates a concurrent write corrupted one of the "
                "files between write and verify"
            )
    except Exception as exc:
        # Fail loud so the launcher falls back to HTTP with a visible
        # error instead of silently serving a broken TLS setup.
        logger.error(
            "tls_cert: post-write verification failed for %s / %s — %s",
            cert_path, key_path, exc,
        )
        # Remove the half-written files so the NEXT call will regenerate
        # cleanly instead of re-using a corrupted pair.
        for _p in (cert_path, key_path):
            try:
                _p.unlink(missing_ok=True)
            except Exception:
                pass
        raise RuntimeError(
            f"TLS certificate was generated but failed post-write "
            f"verification ({exc})"
        ) from exc

    return cert_path, key_path


def ensure_self_signed_cert(
    *, advertise_host: str | None = None,
) -> tuple[pathlib.Path, pathlib.Path] | None:
    """Idempotently ensure a TLS cert exists. Returns (cert, key)
    paths on success, ``None`` when the cryptography package is
    unavailable.

    Call order at server startup:

        1. Read config. If ``tls_cert_path`` is already set AND the
           file exists, return early (operator-managed cert).
        2. If ``cryptography`` is missing, return None — caller stays
           on HTTP and the launcher's WARNING surfaces the state.
        3. Otherwise: generate cert+key in %LOCALAPPDATA%/tls/,
           persist paths back to app_config.json, return the paths.

    The config write is fail-soft: if we cannot persist the paths
    (permission denied, disk full), we still return the generated
    paths so the current run uses TLS; the next launch will re-detect
    the existing files and skip generation.
    """
    try:
        from utils import app_config
        cfg = app_config._config or (
            app_config.load() if app_config.exists() else {}
        )
    except Exception:
        cfg = {}

    # If operator has already configured paths AND they exist, respect
    # their choice — never overwrite an operator-managed cert.
    cert_path_cfg = cfg.get("tls_cert_path") or ""
    key_path_cfg = cfg.get("tls_key_path") or ""
    if cert_path_cfg and key_path_cfg:
        p_cert = pathlib.Path(cert_path_cfg)
        p_key = pathlib.Path(key_path_cfg)
        if p_cert.exists() and p_key.exists():
            return p_cert, p_key
        logger.warning(
            "tls_cert: configured paths do not both exist — "
            "regenerating (cert_exists=%s, key_exists=%s)",
            p_cert.exists(), p_key.exists(),
        )

    if not is_available():
        logger.warning(
            "tls_cert: cryptography package not installed — TLS auto-"
            "gen disabled. Server will start on plain HTTP. Install "
            "``cryptography`` or set ``tls_cert_path`` + "
            "``tls_key_path`` manually to enable HTTPS."
        )
        return None

    # Pick the advertise host from the arg, then config, then hostname.
    if not advertise_host:
        import socket
        advertise_host = cfg.get("advertise_host") or socket.gethostname()

    out_dir = _default_tls_dir()
    try:
        # Reuse existing PEMs in the default location if the operator
        # never set the config paths but a previous run wrote them.
        existing_cert = out_dir / "server.crt"
        existing_key = out_dir / "server.key"
        # F-002 (audit fix): only re-use an existing pair when it
        # actually parses + the key matches the cert. Pre-fix, two
        # files surviving from a previous install (or one half-written
        # by a crashed earlier launch) was enough to "succeed" here,
        # then uvicorn would crash on the first TLS handshake while
        # the launcher already logged success. validate_cert_key_pair
        # raises TLSValidationError when the pair is unusable; we then
        # regenerate instead of returning broken paths.
        _reuse = False
        if existing_cert.exists() and existing_key.exists():
            try:
                validate_cert_key_pair(existing_cert, existing_key)
                _reuse = True
            except TLSValidationError as _vexc:
                logger.warning(
                    "tls_cert: existing pair at %s/%s is unusable (%s) — "
                    "regenerating to avoid silent uvicorn TLS crash.",
                    existing_cert, existing_key, _vexc,
                )
        if _reuse:
            cert_path, key_path = existing_cert, existing_key
            logger.info(
                "tls_cert: re-using existing self-signed cert at %s",
                cert_path,
            )
        else:
            cert_path, key_path = _generate_cert_and_key(
                out_dir, advertise_host=str(advertise_host),
            )
            logger.info(
                "tls_cert: generated self-signed cert at %s (valid 10 years)",
                cert_path,
            )
    except Exception as exc:
        logger.error(
            "tls_cert: cert generation failed — server will start on "
            "plain HTTP (%s)", exc,
        )
        return None

    # F-29 FIX (2026-04-19): use ``app_config.update_atomic`` so the
    # read-merge-write sequence runs under ``_config_lock`` — a
    # concurrent ``save()`` (e.g. settings dialog persisting an
    # operator change) can no longer slip in between our read and
    # write and silently lose its update.
    #
    # SRV-10 invariant preserved via ``skip_token_reencrypt=True``:
    # the on-disk token blob is written back BYTE-FOR-BYTE (no DPAPI
    # roundtrip), so a service-account run that cannot decrypt the
    # interactive-admin's envelope will not destroy it. This is the
    # same property the previous direct-write achieved, but now the
    # write itself is race-free.
    try:
        from utils import app_config as _app_config
        _app_config.update_atomic(
            {
                "tls_cert_path": str(cert_path),
                "tls_key_path": str(key_path),
                "tls_fingerprint": certificate_fingerprint(cert_path),
            },
            skip_token_reencrypt=True,
        )
    except Exception as exc:
        logger.warning(
            "tls_cert: could not persist paths to app_config.json "
            "(non-fatal, will regenerate on next launch): %s", exc,
        )

    return cert_path, key_path


class TLSValidationError(RuntimeError):
    """Raised when a certificate / key pair cannot be safely used for TLS.

    F-002 (audit fix): both ``server.launcher._resolve_tls_paths`` and
    ``ensure_self_signed_cert``'s reuse-existing branch previously
    accepted any non-empty path string and any pair of files that
    happened to exist. Bad PEM material then crashed uvicorn from the
    server worker thread, the launcher's wait-window expired without
    ever observing ``server.started == True``, and ``main.py`` logged
    a successful start against an unbound socket.

    This exception class is the single signal callers branch on. Every
    failure path inside :func:`validate_cert_key_pair` raises a subclass
    or re-raises with this type so the launcher can distinguish
    "config deserves a clean error" from "system-level failure".
    """


def validate_cert_key_pair(
    cert_path: str | pathlib.Path,
    key_path: str | pathlib.Path,
) -> None:
    """Verify ``cert_path`` and ``key_path`` form a usable TLS material pair.

    F-002 (audit fix): performs three independent checks in order:

      1. Both files exist and are non-empty (catches the ``Path.exists()``
         truthy-on-empty-PEM case the original code missed because it
         only checked configured-string truthiness).
      2. The certificate parses as an X.509 PEM (catches truncated /
         corrupted files that pass file-existence but fail PEM parsing).
      3. The key parses as a private key AND its public component
         matches the certificate's subject public key (catches the
         "old cert, new key" mix-up that uvicorn surfaces only at
         the first incoming TLS handshake — long after start_rpc_server
         has logged success).

    Each failure raises :class:`TLSValidationError` with a message that
    names the failed step + path so an operator running ``server.exe``
    from a console can act on it without consulting the source.

    The ``cryptography`` package is optional in this codebase
    (``is_available()`` gates auto-generation). When unavailable, this
    function performs only the file-existence + non-empty check — strict
    PEM and key-match validation is skipped because we have no parser.
    Documented as KNOWN LIMITATION; production deployments install
    ``cryptography`` per ``requirements.txt``, so the strict path is
    always taken in supported environments.

    Raises:
        TLSValidationError: if any check fails. The launcher catches this
            and refuses to register the path pair as TLS material, which
            in turn prevents uvicorn from being asked to bind on
            unusable PEMs.
    """
    cert_p = pathlib.Path(cert_path) if cert_path else None
    key_p = pathlib.Path(key_path) if key_path else None

    # Step 1 — both paths supplied + both files present + both non-empty.
    if not cert_p or str(cert_p).strip() == "":
        raise TLSValidationError(
            "validate_cert_key_pair: cert path is empty"
        )
    if not key_p or str(key_p).strip() == "":
        raise TLSValidationError(
            "validate_cert_key_pair: key path is empty"
        )
    if not cert_p.exists():
        raise TLSValidationError(
            f"validate_cert_key_pair: cert file not found: {cert_p}"
        )
    if not key_p.exists():
        raise TLSValidationError(
            f"validate_cert_key_pair: key file not found: {key_p}"
        )
    try:
        cert_size = cert_p.stat().st_size
        key_size = key_p.stat().st_size
    except OSError as exc:
        raise TLSValidationError(
            f"validate_cert_key_pair: could not stat TLS files: {exc}"
        ) from exc
    if cert_size <= 0:
        raise TLSValidationError(
            f"validate_cert_key_pair: cert file is empty ({cert_p})"
        )
    if key_size <= 0:
        raise TLSValidationError(
            f"validate_cert_key_pair: key file is empty ({key_p})"
        )

    # Steps 2 + 3 require the cryptography package. If it is missing the
    # caller still gets the file-existence guarantee from step 1, which
    # is the primary fix the audit asked for. We log so an operator
    # who hits the legacy "uvicorn crashed silently" failure mode can
    # see why the strict path was skipped.
    if not is_available():
        logger.info(
            "validate_cert_key_pair: cryptography package unavailable — "
            "skipped PEM-parse + key-match checks for %s / %s",
            cert_p, key_p,
        )
        return

    # Step 2 — parse the certificate.
    try:
        from cryptography import x509  # type: ignore
        from cryptography.hazmat.primitives import serialization  # type: ignore
    except ImportError as exc:
        # is_available() returned True a moment ago — this would only
        # happen under a broken install. Treat as KNOWN LIMITATION and
        # raise so we never silently skip the strict check.
        raise TLSValidationError(
            f"validate_cert_key_pair: cryptography import inconsistent: {exc}"
        ) from exc

    try:
        cert_pem = cert_p.read_bytes()
        cert_obj = x509.load_pem_x509_certificate(cert_pem)
    except Exception as exc:
        raise TLSValidationError(
            f"validate_cert_key_pair: cert {cert_p} is not a valid PEM "
            f"X.509 certificate ({type(exc).__name__}: {exc})"
        ) from exc

    # Step 3 — parse the private key + verify it matches the cert.
    try:
        key_pem = key_p.read_bytes()
        key_obj = serialization.load_pem_private_key(key_pem, password=None)
    except Exception as exc:
        raise TLSValidationError(
            f"validate_cert_key_pair: key {key_p} is not a valid PEM "
            f"private key ({type(exc).__name__}: {exc})"
        ) from exc

    try:
        cert_pub = cert_obj.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        key_pub = key_obj.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    except Exception as exc:
        raise TLSValidationError(
            f"validate_cert_key_pair: could not extract public-key bytes "
            f"for comparison ({type(exc).__name__}: {exc})"
        ) from exc

    if cert_pub != key_pub:
        raise TLSValidationError(
            f"validate_cert_key_pair: key {key_p} does not match cert "
            f"{cert_p} — uvicorn would fail at the first TLS handshake"
        )


def certificate_fingerprint(cert_path: str | pathlib.Path) -> str:
    """Return the SHA-256 fingerprint of the DER-encoded cert.

    Format: lowercase hex, no separators. Same byte-stream scheme
    every modern TLS client uses for pin comparison, so a client
    can verify by computing the hash of the cert bytes it received
    during the TLS handshake.
    """
    p = pathlib.Path(cert_path)
    pem = p.read_bytes()
    # Convert PEM → DER so the fingerprint matches browser / openssl
    # output. If cryptography is available we go through it;
    # otherwise strip base64 manually (fallback for cryptography-less
    # setups — we shouldn't get here because is_available() gates
    # generation, but ``certificate_fingerprint`` might be called
    # against an operator-supplied cert).
    try:
        from cryptography import x509  # type: ignore
        from cryptography.hazmat.primitives import serialization  # type: ignore
        cert = x509.load_pem_x509_certificate(pem)
        der = cert.public_bytes(encoding=serialization.Encoding.DER)
    except ImportError:
        import base64
        body_lines: list[str] = []
        in_body = False
        for line in pem.decode("ascii", errors="replace").splitlines():
            if line.startswith("-----BEGIN CERTIFICATE"):
                in_body = True
                continue
            if line.startswith("-----END CERTIFICATE"):
                break
            if in_body:
                body_lines.append(line.strip())
        der = base64.b64decode("".join(body_lines))
    return hashlib.sha256(der).hexdigest()
