"""server/launcher.py
============================================================================
start_rpc_server() — launches uvicorn in a daemon thread inside the
TrademarkMonitor.exe server-mode process. Called from main.py after
database.initialize() and before tray/notifier startup.

R6-13: wraps DB init failures in a structured error reported via /health
so clients see "server not ready" instead of a cryptic timeout.
R5-6: shutdown() drains in-flight requests with a hard timeout, then
sets force_exit=True.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path

import uvicorn

from server import rpc_app

logger = logging.getLogger(__name__)

# F-06: OS-level file locking. ``msvcrt`` on Windows, ``fcntl`` on POSIX.
# Either one closes the cross-process TOCTOU window that the prior
# read-then-write pid-file scheme left open. Falls back to "no OS lock,
# content-only check" on the rare platform that has neither (preserves
# behaviour but logs a one-time warning).
try:
    import msvcrt  # type: ignore
    _PID_LOCK_BACKEND = 'msvcrt'
except ImportError:
    msvcrt = None  # type: ignore
    try:
        import fcntl  # type: ignore
        _PID_LOCK_BACKEND = 'fcntl'
    except ImportError:
        fcntl = None  # type: ignore
        _PID_LOCK_BACKEND = 'none'

_server: uvicorn.Server | None = None
_thread: threading.Thread | None = None
_pid_lock_path: Path | None = None
# F-06: keep the file handle alive for as long as the lock should be held.
# Closing the handle releases the OS lock — letting the GC do it would
# be a silent self-revoke. The module-level reference IS the lock.
_pid_lock_handle = None


def _pid_lock_file() -> Path:
    """Return the per-user RPC pid-lock path."""
    from utils.helpers import BASE_DIR
    return Path(BASE_DIR) / "rpc.pid"


def _is_alive(pid: int) -> bool:
    """Best-effort process-alive check — Windows + POSIX."""
    if pid <= 0:
        return False
    try:
        # ``os.kill(pid, 0)`` raises OSError if the process is dead
        # on POSIX, and succeeds on Windows if the PID belongs to a
        # running process the current user can signal.
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False
    except OSError:
        return False


def _try_os_lock(fh) -> bool:
    """F-06: take an exclusive non-blocking OS lock on the open file ``fh``.

    Returns True on success, False when another process holds the lock.
    Returns True on platforms with no lock backend (so behaviour degrades
    gracefully to the prior content-only scheme).
    """
    if _PID_LOCK_BACKEND == 'msvcrt':
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except (OSError, PermissionError):
            return False
    if _PID_LOCK_BACKEND == 'fcntl':
        try:
            fcntl.lockf(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except (OSError, PermissionError):
            return False
    # No backend available — best-effort, can't enforce.
    return True


def _release_os_lock(fh) -> None:
    """F-06: release the OS-level lock taken by ``_try_os_lock``."""
    if fh is None:
        return
    try:
        if _PID_LOCK_BACKEND == 'msvcrt':
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        elif _PID_LOCK_BACKEND == 'fcntl':
            fcntl.lockf(fh.fileno(), fcntl.LOCK_UN)
    except Exception as exc:
        logger.debug('_release_os_lock: unlock failed: %s', exc)


def _acquire_pid_lock() -> None:
    """Batch 06 / Snake.md 3.6: refuse to start a second server in
    the same process tree.

    ``write_lock`` is a ``threading.RLock`` — correct for one process,
    useless across processes. If an operator ever double-launches the
    exe (accidental task-scheduler duplication, drag-and-drop, a
    watchdog script forgetting the first instance is alive), each
    process gets its own RLock and SQLite WAL writers begin
    interleaving without in-process serialisation.

    ════════════════════════════════════════════════════════════════════
    F-06 INVARIANT (audit follow-up 2026-04-19) — read before editing:
    ════════════════════════════════════════════════════════════════════
    The OS-level file lock IS the source of truth for ownership.
    The PID file content is ADVISORY metadata, kept only so that:

      1. ``test_pid_lock_refuses_if_alive_pid_recorded`` can assert
         the legacy "alive PID rejection" semantics (back-compat).
      2. Operators inspecting the file can identify the owning PID
         without attaching a debugger.

    Because of that ordering, the legitimate decision matrix is:

        | OS lock   | PID content   | decision                      |
        |-----------|---------------|-------------------------------|
        | acquired  | empty/dead    | proceed (we own it)           |
        | acquired  | alive PID     | refuse (legacy semantics)     |
        | denied    | (irrelevant)  | refuse (another live owner)   |

    The "OS lock denied + content reads dead PID" row (a transient SMB
    /NFS glitch where the lock RPC failed but the OWNER had already
    crashed) is treated as REFUSE. We do not second-guess the lock —
    the next call (after the glitch clears) will succeed naturally.
    Any future change that promotes content to authoritative status
    re-opens the cross-process TOCTOU this fix closed.
    ════════════════════════════════════════════════════════════════════

    F-06 (2026-04-19): the original "read content, check PID alive,
    write our PID" sequence had no OS-level locking — two processes
    racing into ``_acquire_pid_lock`` could BOTH pass the existence /
    alive checks before either wrote, leaving the file pointing at one
    while the other ran unprotected. The exe path is mitigated by
    ``main._acquire_single_instance_lock`` (msvcrt on app.lock), but
    sibling code paths (test runners, ``scripts/dr_drill.py``, manual
    ``python -c`` invocations) bypass that guard entirely. The fix:

      1. mkdir parent.
      2. Read existing content BEFORE opening for the stale-PID check.
      3. Open the file ('a+') and take an exclusive OS-level lock.
         Failure here = another live process holds it → refuse.
      4. With the OS lock held, inspect the pre-existing content. If
         the recorded PID is alive (the legacy semantics that
         ``test_pid_lock_refuses_if_alive_pid_recorded`` exercises),
         release + refuse.
      5. Otherwise (file missing, stale dead PID, or our own re-entry
         in tests) truncate + write our PID.
      6. Stash the open handle in ``_pid_lock_handle`` so the OS lock
         outlives this function call. Closing the handle releases the
         lock — that is exactly what ``_release_pid_lock`` does.
    """
    global _pid_lock_path, _pid_lock_handle
    path = _pid_lock_file()
    path.parent.mkdir(parents=True, exist_ok=True)

    # Read any pre-existing content BEFORE we open the file (the open
    # in 'a+' mode does not truncate, so this snapshot is still valid
    # afterwards — but reading it first keeps the stale-PID check
    # independent of file-handle state).
    existing_pid = 0
    if path.exists():
        try:
            raw = path.read_text(encoding="utf-8").strip()
            if raw.isdigit():
                existing_pid = int(raw)
        except Exception:
            existing_pid = 0

    # Open for read/write/append. Do NOT truncate yet — we need to
    # inspect content + we must not destroy a sibling's PID before
    # confirming we hold the lock.
    try:
        fh = open(path, 'a+')
    except OSError as exc:
        raise RuntimeError(
            f"Cannot open RPC pid-lock at {path}: {exc}"
        ) from exc

    # Try OS-level exclusive lock (non-blocking). If denied, another
    # live process is currently holding it — refuse fast.
    if not _try_os_lock(fh):
        try:
            fh.close()
        except Exception:
            pass
        raise RuntimeError(
            f"Another RPC server is currently locking {path}. "
            f"Stop the running instance before starting a new one."
        )

    # OS lock acquired. Re-validate the file's PID content for the
    # legacy stale-detection semantics (a sibling that wrote a PID but
    # never used OS-locking — e.g. a process from before this fix
    # rolled out). If the recorded PID is alive, surrender our lock
    # and refuse so the existing semantics ``test_pid_lock_refuses_if_alive_pid_recorded``
    # exercises continue to hold.
    if existing_pid and _is_alive(existing_pid):
        _release_os_lock(fh)
        try:
            fh.close()
        except Exception:
            pass
        raise RuntimeError(
            f"Another RPC server is already running (pid={existing_pid}). "
            f"Stop it before starting a new instance, or delete "
            f"{path} if you are certain it's stale."
        )

    if existing_pid and not _is_alive(existing_pid):
        # Stale lock — the recorded PID is dead. The OS lock is now
        # ours; safe to overwrite.
        # F-06 R3 follow-up (audit 2026-04-19): explicit mismatch log
        # with structured wording so a future operator grep'ing for
        # "pid-lock mismatch" lands on the exact debugging context.
        # Distinguishes the "owner crashed mid-run" scenario from a
        # genuine first-launch (no file at all), which the warning
        # below would NOT fire for.
        logger.warning(
            'pid-lock mismatch at %s: PID file exists with dead pid %s '
            'but no OS lock was held — treating as stale (the previous '
            'owner crashed without releasing). Reusing the slot.',
            path, existing_pid,
        )

    # Write our PID atomically: truncate first, then write+flush+fsync.
    try:
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
        try:
            os.fsync(fh.fileno())
        except OSError:
            pass  # fsync may not be supported on the underlying FS
    except Exception:
        _release_os_lock(fh)
        try:
            fh.close()
        except Exception:
            pass
        raise

    # CRITICAL: keep the handle alive — closing it releases the OS lock.
    _pid_lock_handle = fh
    _pid_lock_path = path
    if _PID_LOCK_BACKEND == 'none':
        logger.warning(
            'RPC pid-lock acquired at %s WITHOUT OS-level locking '
            '(no backend available on this platform — relying on '
            'content-only stale detection).', path,
        )
    else:
        logger.info(
            'RPC pid-lock acquired at %s (backend=%s)',
            path, _PID_LOCK_BACKEND,
        )


def _release_pid_lock() -> None:
    """LCH-03 FIX (2026-04-17): promote release failures from DEBUG to
    WARNING. The pid-lock is what prevents a double-start of the RPC
    server; if a crash left it on disk an operator needs to see *why*
    the cleanup failed — previously the unlink failure only showed up
    at DEBUG which is disabled in production. A WARNING is still
    non-fatal (startup recovery in ``_acquire_pid_lock`` handles stale
    locks) but now the operator can correlate it with a
    filesystem/permission issue that might otherwise recur.

    F-06: also unlock + close the OS-level file handle BEFORE unlink so
    the lock is surrendered cleanly. Order matters on Windows where
    deleting a locked file can fail with sharing-violation.
    """
    global _pid_lock_path, _pid_lock_handle
    if _pid_lock_handle is not None:
        _release_os_lock(_pid_lock_handle)
        try:
            _pid_lock_handle.close()
        except Exception as exc:
            logger.debug('_release_pid_lock: close failed: %s', exc)
        _pid_lock_handle = None
    if _pid_lock_path is None:
        return
    try:
        _pid_lock_path.unlink(missing_ok=True)
    except Exception as exc:
        logger.warning(
            'pid-lock release failed for %s: %s — next RPC start will '
            'treat this as a stale lock and recover if the PID is dead.',
            _pid_lock_path, exc,
        )
    _pid_lock_path = None


def initialize_database_safely() -> None:
    """R6-13: wrap database.initialize() with structured error handling.

    On any failure (read-only DB, locked DB, WAL on SMB), we set the
    rpc_app init-error flag so /health returns a 503 with the reason
    instead of the server thread crashing silently.
    """
    try:
        from modules import database
        database.initialize()
        rpc_app.set_init_error(None)
    except PermissionError as exc:
        rpc_app.set_init_error(f"Permission denied: {exc}")
        logger.critical("R6-13: DB init permission error: %s", exc)
        raise
    except Exception as exc:
        msg = f"{type(exc).__name__}: {exc}"
        rpc_app.set_init_error(msg)
        logger.critical("R6-13: DB init failed: %s", msg, exc_info=True)
        raise


def _resolve_tls_paths(
    actual_bind_host: str | None = None,
) -> tuple[str | None, str | None]:
    """Read TLS paths from app_config.json, auto-generating if needed.

    Batch 05 / Snake.md 3.1: when both ``tls_cert_path`` and
    ``tls_key_path`` are set, uvicorn starts HTTPS-only.

    error.md #34 (C1): if BOTH paths are missing AND the server is
    binding to a non-loopback interface AND the ``cryptography``
    package is installed, we auto-generate a self-signed cert into
    %LOCALAPPDATA%/TrademarkMonitor/tls/. The paths are persisted
    back to app_config.json so subsequent launches skip generation.
    An operator-supplied cert is never overwritten (detected via the
    config fields being set + files existing).

    SRV-TLS-RACE FIX (2026-04-18): ``actual_bind_host`` is the ground
    truth from the caller (``start_rpc_server`` knows the real host).
    The prior version read ``bind_host`` from cfg only — if cfg was
    still ``None`` at this moment (app_config not yet loaded by main),
    non_loopback resolved to False and auto-gen was silently skipped,
    leaving the server on HTTP despite binding to 0.0.0.0. Passing the
    authoritative host bypasses that timing trap.

    Falls back to HTTP with a loud WARNING when auto-gen is not
    possible — the warning telling the operator to install
    ``cryptography`` or configure a cert manually.
    """
    try:
        from utils import app_config
        cfg = app_config._config or (
            app_config.load() if app_config.exists() else {}
        )
    except Exception as _cfg_exc:
        # SRV-15 FIX (2026-04-17): distinguish "no config yet" (routine
        # first-launch path, logged at DEBUG) from "config file exists
        # but could not be parsed/decrypted" (misconfigured production
        # deployment that *should* have TLS but is silently falling
        # back to HTTP — logged at ERROR so the operator sees it). The
        # old ``except Exception: cfg = {}`` was uniform silence and
        # let a corrupt config ship traffic in cleartext without a
        # single line in the log explaining why.
        try:
            from utils import app_config as _ac_probe
            _cfg_present = _ac_probe.exists()
        except Exception:
            _cfg_present = False
        if _cfg_present:
            logger.error(
                'TLS resolution: app_config.json is present but could '
                'not be loaded (%s: %s) — server will fall back to HTTP. '
                'Fix the config or regenerate it via the first-run wizard '
                'to restore TLS.',
                type(_cfg_exc).__name__, _cfg_exc,
            )
        else:
            logger.debug(
                'TLS resolution: app_config not yet present (%s) — '
                'proceeding with auto-gen / HTTP fallback as appropriate.',
                _cfg_exc,
            )
        cfg = {}
    cert = cfg.get("tls_cert_path") or None
    key = cfg.get("tls_key_path") or None
    if cert and key:
        # F-002 (audit fix): validate the configured pair before
        # returning it as TLS material. Pre-fix, any non-empty string
        # was accepted; uvicorn then raised from the worker thread
        # AFTER the launcher had logged success, leaving clients
        # pointed at an unbound socket. validate_cert_key_pair
        # checks file existence + non-empty + PEM-parses cert + parses
        # key + asserts subject-public-key match. On failure we LOG
        # AND FALL THROUGH to the auto-gen branch instead of returning
        # broken paths so the operator gets either a working server
        # (TLS via fresh material) or a loud refusal-to-start.
        try:
            from utils import tls_cert as _tls_cert
            _tls_cert.validate_cert_key_pair(cert, key)
            return cert, key
        except Exception as _vexc:
            logger.error(
                "TLS resolution: configured pair (cert=%s, key=%s) failed "
                "validation: %s — falling back to auto-gen / refusal so "
                "uvicorn does not crash silently mid-startup.",
                cert, key, _vexc,
            )
            # Fall through — auto-gen branch below will either produce
            # a fresh valid pair or return (None, None) which surfaces
            # as a startup failure when start_rpc_server detects
            # server.started never went True.

    # Auto-generate only on explicit opt-in OR on non-loopback binds
    # where plaintext HTTP would expose the token to the LAN.
    # SRV-TLS-RACE FIX: prefer the authoritative host from the caller;
    # fall back to cfg only when the caller didn't know (legacy path).
    bind_host = (
        (actual_bind_host or str(cfg.get("bind_host", ""))).strip()
    )
    # Heuristic: 127.*, ::1, and localhost are safe for HTTP-only
    # (dev/test). Anything else is a production bind and deserves TLS.
    non_loopback = bool(bind_host) and not (
        bind_host.startswith("127.")
        or bind_host in {"::1", "localhost", ""}
    )
    auto_gen_enabled = bool(cfg.get("tls_auto_generate", non_loopback))
    if not auto_gen_enabled:
        return None, None

    try:
        from utils import tls_cert
        generated = tls_cert.ensure_self_signed_cert()
    except Exception as exc:
        logger.warning("TLS auto-generation failed: %s", exc)
        return None, None
    if generated is None:
        return None, None
    cert_path, key_path = generated
    return str(cert_path), str(key_path)


def _maybe_start_lan_discovery(host: str, port: int) -> None:
    """Start the UDP discovery responder so fresh clients can find us
    without an IP being typed in by hand.

    Best-effort: if the bind fails (another responder running, port
    permission denied) we log and move on — discovery is a convenience,
    not a correctness requirement.
    """
    try:
        from utils import app_config, lan_discovery
        cfg = app_config._config or {}
        if cfg.get("disable_lan_discovery"):
            logger.info("lan_discovery: disabled via app_config flag")
            return
        import socket
        advertise = cfg.get("advertise_host") or host
        if advertise in ("0.0.0.0", "::", ""):
            advertise = socket.gethostname()
        from utils.app_config import APP_VERSION
        lan_discovery.start_responder(
            advertise_host=advertise,
            rpc_port=port,
            version=APP_VERSION,
            # Paranoid deployments can hide version/hostname in the UDP
            # reply — the wizard's "Discover" button still surfaces host+
            # port, but an opportunistic LAN scanner no longer learns the
            # exact build number for targeted-CVE exploitation.
            minimal_reply=bool(cfg.get("discovery_minimal_reply", False)),
        )
    except Exception as exc:
        logger.warning("lan_discovery start failed (non-fatal): %s", exc)


def start_rpc_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    token: str = "",
    log_level: str = "warning",
) -> uvicorn.Server:
    """Spin up the FastAPI app on a daemon thread.

    Returns the uvicorn.Server object so the caller (main.py) can later
    call shutdown() during _quit_app().
    """
    global _server, _thread

    if _server is not None:
        logger.warning("start_rpc_server: already running, returning existing")
        return _server

    # Batch 06 / Snake.md 3.6: refuse to start if another instance is
    # already holding the pid-lock. Must come BEFORE ``rpc_app.configure``
    # so we don't mutate the token global for a process we're about to abort.
    _acquire_pid_lock()

    # error.md #33 (H2): also pass the per-client tokens list so the
    # registry is populated at startup. A malformed list is tolerated
    # by ``configure`` (bad entries get dropped with a WARNING) so a
    # typo in app_config.json cannot take the whole server offline.
    _additional_tokens: list = []
    try:
        from utils import app_config as _ac
        _raw = _ac.get("tokens", [])
        if isinstance(_raw, list):
            _additional_tokens = _raw
    except Exception as exc:
        logger.warning(
            "launcher: could not load 'tokens' list from app_config "
            "— falling back to single-token mode (%s)", exc,
        )
    rpc_app.configure(token, additional_tokens=_additional_tokens)
    # Pull the change-log ring capacity + retention knobs from
    # app_config.json so operators can tune them per-deployment
    # without code changes. Safe to call even if the config is
    # missing — the helper falls back to compiled-in defaults.
    try:
        rpc_app.apply_change_log_config_from_app_config()
    except Exception as exc:
        logger.warning(
            "launcher: apply_change_log_config_from_app_config failed "
            "— falling back to defaults (%s)", exc,
        )
    # error.md #25 — snapshot the caller allowlist from app_config.
    # Feature is opt-in: an empty / missing list leaves the allowlist
    # at ``None`` (disabled) so the server accepts any X-Caller-User
    # the bearer token sends, matching legacy behaviour.
    try:
        rpc_app._load_caller_allowlist()
    except Exception as exc:
        logger.warning(
            "launcher: caller allowlist snapshot failed — "
            "defaulting to disabled (%s)", exc,
        )

    # F-004 audit fix: subscribe the change log so cross-client
    # invalidation via /changes actually works. Without this call the
    # _change_log deque is never populated and clients never see each
    # other's changes.
    rpc_app.subscribe_change_log()

    # Issues 001/008 FIX (2026-04-18): the former ``freeze_active_scope``
    # call was deleted. The R6-6 flag it set became a no-op after F-012
    # (see utils/app_state.py for the history). RPC scope isolation is
    # provided by the per-request ``_current_scope_cv`` set from the
    # X-Caller-Scope header, which ``get_active_scope`` consults before
    # the singleton — no freezing required or performed.

    # Batch 05 / Snake.md 3.1: optional TLS. When cert/key paths are
    # present, uvicorn serves HTTPS. When they're absent AND the bind
    # address is non-loopback, emit a CRITICAL warning — the bearer
    # token travels in clear on that LAN, so every auth check is
    # ultimately irrelevant.
    tls_cert, tls_key = _resolve_tls_paths(actual_bind_host=host)

    # SRV-TLS-RACE FIX (2026-04-18): self-heal fallback. A prior launch
    # showed ``_resolve_tls_paths`` returning (None, None) silently on a
    # non-loopback bind — app_config hadn't finished loading, so the
    # auto-gen opt-in evaluated False and no tls_cert call ever fired.
    # If we're still empty AND this is a production bind AND
    # ``cryptography`` is available, make one direct attempt here: the
    # authoritative host is known and app_config is guaranteed live by
    # this point (we already acquired the pid-lock above).
    if not tls_cert and host not in ("127.0.0.1", "localhost", "::1"):
        try:
            from utils import tls_cert as _tls_mod
            if _tls_mod.is_available():
                _generated = _tls_mod.ensure_self_signed_cert(
                    advertise_host=host,
                )
                if _generated is not None:
                    tls_cert = str(_generated[0])
                    tls_key = str(_generated[1])
                    logger.info(
                        'start_rpc_server: self-heal TLS engaged — cert '
                        'at %s', tls_cert,
                    )
        except Exception as _heal_exc:
            logger.warning(
                'start_rpc_server: self-heal TLS attempt failed (%s) — '
                'falling back to HTTP', _heal_exc,
            )

    if not tls_cert and host not in ("127.0.0.1", "localhost", "::1"):
        # F-26 fix (2026-04-19): refuse to start unless the operator
        # explicitly opted out via ``"tls_required": false`` in
        # app_config.json. Pre-fix: only a CRITICAL log warning fired
        # — easy to miss, especially in PyInstaller builds where logs
        # may be invisible until the operator opens %LOCALAPPDATA%
        # log folders. A deployment that lost the ``cryptography``
        # package (uninstalled, broken venv, missing wheel in a frozen
        # build) silently downgraded from HTTPS to HTTP and shipped
        # the bearer token in cleartext to every host on the LAN.
        # Secure-by-default: refuse to start. Operator must either:
        #   1. install ``cryptography`` so auto-gen works, OR
        #   2. provide manual ``tls_cert_path`` + ``tls_key_path``, OR
        #   3. set ``tls_required: false`` (NOT recommended).
        try:
            from utils import app_config as _ac
            tls_required = bool(_ac.get('tls_required', True))
        except Exception as _cfg_exc:
            # If we can't read the config, fail closed — security default.
            logger.warning(
                'start_rpc_server: could not read tls_required from config '
                '(%s) — assuming True (secure default).', _cfg_exc,
            )
            tls_required = True

        if tls_required:
            raise RuntimeError(
                f'F-26: refusing to start RPC server on plaintext HTTP for '
                f'non-loopback host {host!r}. The bearer token would travel '
                f'in cleartext to every device on the LAN. Resolve by ONE of:\n'
                f'  1. install the "cryptography" Python package so TLS auto-'
                f'generation works (recommended);\n'
                f'  2. provide a CA-issued cert via "tls_cert_path" + '
                f'"tls_key_path" in app_config.json;\n'
                f'  3. set "tls_required": false in app_config.json (NOT '
                f'recommended — only for documented dev/test setups).'
            )

        # Operator opted out — proceed with plaintext but log as loud as
        # possible so the choice is visible in any captured log.
        logger.critical(
            'start_rpc_server: binding to non-loopback host %r WITHOUT TLS '
            '(tls_required=false in config). The bearer token travels in '
            'plaintext on this LAN. This is INSECURE — use only for dev/test.',
            host,
        )

    uvicorn_kwargs: dict = dict(
        app=rpc_app.app,
        host=host,
        port=port,
        workers=1,
        limit_concurrency=32,
        # Issue 6 (2026-04-22): uvicorn's default keep-alive timeout is
        # 5 seconds. The desktop client's requests.Session reuses pooled
        # sockets across bursty UI traffic spaced ~6–12 seconds apart,
        # so the server had already closed the socket by the time the
        # next RPC arrived. Result: benign
        # RemoteDisconnected("Remote end closed connection without
        # response") on attempt 1, then success on a fresh connection.
        #
        # Raising the idle window to 30 seconds aligns the server with
        # the client's real request cadence (watchdog + change listener
        # + user-driven reads) and removes most of that transport churn
        # at the source without changing application semantics.
        timeout_keep_alive=30,
        log_level=log_level,
        access_log=False,
        loop="asyncio",
        # F-014: disable uvicorn's default LOGGING_CONFIG. The default
        # dict references formatters via string class names
        # ("()": "uvicorn.logging.DefaultFormatter") which logging.config
        # .dictConfig resolves at runtime via importlib + getattr. In a
        # PyInstaller --onefile build the lookup fails with the cryptic
        # "Unable to configure formatter 'default'" because the frozen
        # module path doesn't expose the class via the same import name.
        # Passing log_config=None makes uvicorn skip its own dictConfig
        # and fall back to the existing root logger that
        # app_logger.setup_logging() already configured before this
        # launcher runs — same handlers, same format, no double config.
        log_config=None,
    )
    if tls_cert and tls_key:
        uvicorn_kwargs["ssl_keyfile"] = tls_key
        uvicorn_kwargs["ssl_certfile"] = tls_cert
        logger.info(
            'start_rpc_server: TLS enabled (cert=%s, key=%s)', tls_cert, tls_key,
        )
    config = uvicorn.Config(**uvicorn_kwargs)
    server = uvicorn.Server(config)

    # F-002 (audit fix): capture the worker's terminal exception so the
    # parent thread can include it in the startup-failed error instead
    # of just logging it and continuing as if nothing happened.
    _worker_exc: dict[str, BaseException | None] = {"exc": None}

    def _run() -> None:
        try:
            server.run()
        except BaseException as run_exc:  # uvicorn raises TLS errors here
            logger.exception("RPC server crashed")
            _worker_exc["exc"] = run_exc

    thread = threading.Thread(target=_run, name="rpc-server", daemon=True)
    thread.start()

    # Wait briefly for server.started flag (uvicorn sets it after binding).
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if getattr(server, "started", False):
            break
        # F-002: short-circuit the wait the moment the worker has died.
        # Without this we used to spin out the full 5s only to claim
        # success; now we exit immediately and raise.
        if _worker_exc["exc"] is not None or not thread.is_alive():
            break
        time.sleep(0.05)

    # F-002 (audit fix): explicit started-flag check + dead-thread check.
    # Pre-fix, the launcher unconditionally assigned ``_server`` and
    # logged success after the wait window. Now we refuse to register
    # the server, refuse to start LAN discovery, and raise a typed
    # exception that ``main.py`` can surface to the operator. Releasing
    # the discovery responder is critical: a "server-up" beacon paired
    # with a non-listening socket is exactly the misleading state F-002
    # documents.
    if not getattr(server, "started", False):
        # Guarantee the discovery responder is not started — a
        # "server-up" beacon paired with a non-listening socket is the
        # exact misleading state F-002 documents.
        try:
            from utils import lan_discovery as _lan_discovery
            _lan_discovery.stop_responder(timeout=1.0)
        except Exception:
            pass  # never fatal during a startup-failure path
        worker_exc = _worker_exc["exc"]
        cause_msg = (
            f" Worker exception: {type(worker_exc).__name__}: {worker_exc}"
            if worker_exc is not None else
            " Worker exited without raising — likely a TLS / port-binding "
            "failure swallowed inside uvicorn."
        )
        raise RuntimeError(
            f"start_rpc_server: uvicorn did not bind on {host}:{port} "
            f"within 5s. NOT registering the server, NOT starting LAN "
            f"discovery, NOT logging the misleading 'server started' "
            f"line. Resolve the underlying issue (most often: invalid "
            f"TLS cert/key pair, port already in use, or insufficient "
            f"permissions to bind the requested host/port) and retry."
            f"{cause_msg}"
        )

    _server = server
    _thread = thread
    logger.info("RPC server started on %s:%s", host, port)

    # Zero-config LAN discovery: announce ourselves on UDP so client PCs
    # that haven't been pre-configured with an IP can find us through the
    # wizard's "Discover Servers" button.
    _maybe_start_lan_discovery(host, port)
    return server


def shutdown(timeout_seconds: float = 5.0) -> None:
    """R5-6 / R2-7: graceful drain with hard force_exit fallback.

    Batch 06 / Snake.md 3.16: the legacy drain loop only counted TCP
    connections. A client that closed its socket mid-RPC left the
    dispatch thread inside ``write_lock`` on a long UPDATE —
    ``force_exit = True`` then aborted the event loop while SQLite
    was mid-transaction. Now we ALSO try to acquire ``write_lock``
    briefly before force-exit; if the lock is held we log who has it
    (best effort) and extend the wait slightly before the hard stop.
    """
    global _server, _thread
    if _server is None:
        return
    # Stop the discovery responder first — a stray probe arriving while
    # uvicorn is already mid-shutdown would fail loudly in the log.
    try:
        from utils import lan_discovery
        lan_discovery.stop_responder(timeout=1.0)
    except Exception as exc:
        logger.debug("lan_discovery.stop_responder failed: %s", exc)
    server = _server
    server.should_exit = True
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        active = 0
        for s in (server.servers or []):
            try:
                active += len(s.connections)
            except Exception:
                pass
        if active == 0:
            break
        time.sleep(0.1)

    # Batch 06 / Snake.md 3.16: give an in-flight write a brief
    # chance to finish before we yank the event loop out from under
    # it. The RLock supports ``acquire(timeout=...)``. If we get it,
    # we release immediately — the goal is only to wait for the
    # current writer to commit.
    try:
        from utils import write_lock as _wl
        remaining = max(0.0, deadline - time.monotonic())
        grace = max(remaining, 1.0)  # at least 1s for a commit to land
        got = _wl.write_lock.acquire(timeout=grace)
        if got:
            try:
                logger.info('shutdown: write_lock drained cleanly')
            finally:
                _wl.write_lock.release()
        else:
            logger.warning(
                'shutdown: write_lock still held after %.1fs grace — '
                'proceeding to force_exit. A worker thread may be '
                'mid-transaction.', grace,
            )
    except Exception as exc:
        logger.warning('shutdown: write_lock drain probe failed: %s', exc)

    server.force_exit = True
    # LCH-02 FIX (2026-04-17): check that the thread actually exited
    # within the timeout. Previously ``join(timeout=2.0)`` returned
    # silently even when the thread was still running — the caller
    # then set ``_server = None`` and ``_thread = None``, orphaning
    # the live thread. A subsequent start_rpc_server in the same
    # process could then race on the port bind while the old uvicorn
    # loop was still accepting. We now log a WARNING if the join
    # times out so the operator / test harness sees the state.
    if _thread is not None:
        _thread.join(timeout=2.0)
        if _thread.is_alive():
            logger.warning(
                'shutdown: uvicorn thread did not terminate within 2s '
                'of force_exit — it is a daemon thread so the process '
                'will still exit cleanly, but any subsequent '
                'start_rpc_server() call in THIS process may race on '
                'the listening socket. If you are running tests that '
                'restart the server in-process, widen the join timeout '
                'or investigate which handler is blocking shutdown.',
            )
    _server = None
    _thread = None
    # ─────────────────────────────────────────────────────────────────
    # SRV-08 FIX (2026-04-17): perform the in-process cleanup (unsub +
    # scope unfreeze) BEFORE releasing the pid-lock. The pid-lock is
    # the gate a subsequent start_rpc_server() in the same process
    # waits on — if we release it first, a second start can race in
    # and re-subscribe to the change_log while the OLD subscribers are
    # still attached, producing double-writes on every event.
    # ─────────────────────────────────────────────────────────────────
    # F-046 (correct.md #13): release the event_bus subscriptions the
    # change log took out at startup. A subsequent start_rpc_server() in
    # the same process (tests, role flips) must begin with a clean slate.
    try:
        rpc_app.unsubscribe_change_log()
    except Exception as exc:
        logger.warning("unsubscribe_change_log failed: %s", exc)
    # Issues 001/008 FIX (2026-04-18): the former ``unfreeze_active_scope``
    # call was deleted alongside its setter. See the matching comment in
    # ``start_rpc_server``.
    # NOW the pid-lock can be released so the next start_rpc_server sees
    # a fully-cleaned process (Batch 06 / Snake.md 3.6 semantics kept).
    _release_pid_lock()
    logger.info("RPC server stopped")


def is_running() -> bool:
    return _server is not None and _thread is not None and _thread.is_alive()
