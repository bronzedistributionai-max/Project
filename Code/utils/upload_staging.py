"""utils/upload_staging.py
============================================================================
Client-side file staging helper (F-4 / F-8 / R3-9 / R5-3 / R5-7 / R2-14).

The api_client uses this to copy files into the shared staging directory
before issuing RPC calls that take a path argument. The server reads from
its local view of the same directory.

Strategies (F-8):
    A. Auto-stage  — single-call functions (case_service.create/update_case
       file_specs). The proxy stages on entry and cleans up after.
    B. Explicit    — multi-call wizard sequences (excel_importer). The UI
       calls stage_for_upload() once at wizard start and cleanup_staged()
       at the end. The proxy detects already-staged paths and passes them
       through.

Server mode: stage_for_upload is a no-op pass-through that returns the
original path (file is already on the server's filesystem).

R5-7: config is loaded lazily inside each function so importing this
module without an app_config.json present does not raise.
R5-3: path comparisons use os.path.normcase to handle Windows
case-insensitivity.
R2-14: a `<uuid>.lock` marker file protects in-flight uploads from the
startup orphan sweep.
"""

from __future__ import annotations

import concurrent.futures
import enum
import logging
import os
import shutil
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


class UNCOperationTimeout(RuntimeError):
    """Raised when a short UNC / SMB call blocks beyond its timeout.

    A dedicated type so the UI can tell "server is slow / unreachable"
    apart from generic I/O errors and offer a retry or switch-to-manual
    option instead of a confusing generic traceback.
    """


# ──────────────────────────────────────────────────────────────────────
# 2026-04-23 — Classified probe exceptions (F-share-probe-classify)
# ──────────────────────────────────────────────────────────────────────
# Pre-fix the probe distinguished failure modes ONLY by the ``str(exc)``
# wording the caller happened to render. Two phase-1 failures (cold
# SMB handshake timeout vs. share-not-existing) shared
# ``RuntimeError`` and ``FileNotFoundError`` respectively, but a UI
# trying to render a tailored remediation could only string-match on
# the message — fragile and silently breakable on any wording tweak.
#
# Each subclass below pins ONE specific failure mode. Existing callers
# that catch ``FileNotFoundError`` / ``RuntimeError`` /
# ``PermissionError`` keep working unchanged (subclassing is
# backward-compatible). New code uses ``probe_share_access_classified``
# which returns a structured ``ShareProbeResult`` with a
# ``ShareProbeStatus`` enum the UI maps to specific user messages.

class ShareUnreachableError(UNCOperationTimeout):
    """Phase 1 (parent share) timed out — network/firewall/server-down.

    Subclass of ``UNCOperationTimeout`` (which is a ``RuntimeError``)
    so existing ``except RuntimeError:`` handlers continue to work.
    """


class ShareNotFoundError(FileNotFoundError):
    """Phase 1 (parent share) returned False — share doesn't exist.

    The TCP+SMB layers reached the server in time, but the named
    share is not exported on it. Typically a share-name typo or a
    server that lost its SMB exports.
    """


class StagingSubfolderMissingError(FileNotFoundError):
    """Phase 2 (subfolder) returned False — share OK, subfolder absent.

    The most common production cause: SMB share configured manually
    via ``net share`` without the wizard's Auto-Setup, OR the
    subfolder was deleted out-of-band. Self-heals on the next server
    restart (server bootstrap recreates it).
    """


class StagingSubfolderProbeHangError(UNCOperationTimeout):
    """Phase 2 (subfolder) timed out AFTER the share was reachable.

    Rare. Usually antivirus real-time scan holding the subfolder, a
    filter driver, or an exclusive handle. Distinct from
    ``ShareUnreachableError`` because the network IS fine — only this
    specific path is hung.
    """


# ──────────────────────────────────────────────────────────────────────
# Classified probe result — structured signal for the UI layer.
# ──────────────────────────────────────────────────────────────────────
# The UI maps ``ShareProbeStatus`` → tailored remediation message
# instead of rendering the raw exception text. Five states cover every
# documented failure path of ``probe_share_access``:
#
#   * OK                          — happy path, both phases passed.
#   * NETWORK_UNREACHABLE         — phase 1 ``UNCOperationTimeout``:
#                                   the parent-share probe did not
#                                   finish within the budget. Honest
#                                   scope: this covers BOTH
#                                   (a) genuine network / firewall /
#                                   server-off issues AND (b) SMB
#                                   authentication negotiation that
#                                   ran past the timeout (common when
#                                   Windows has no cached credentials
#                                   for the server). The ``user_message``
#                                   explains both causes and the fix
#                                   for the auth case — see the
#                                   2026-04-23 message update for the
#                                   evidence chain that drove this.
#   * SHARE_NOT_FOUND             — phase 1 returned False: server is up
#                                   but the named share is not exported.
#   * CREDENTIALS_REJECTED        — Windows refused the SMB credentials
#                                   (WinError 86 / 1326 / "logon failure"
#                                   text). Detected anywhere along the
#                                   probe via ``UNCAuthenticationError``.
#   * STAGING_SUBFOLDER_MISSING   — phase 2 returned False. The most
#                                   common production cause: SMB share
#                                   set up manually via ``net share``
#                                   without the wizard's mkdir step,
#                                   OR the subfolder was deleted
#                                   out-of-band. Admin action: start
#                                   the server app (auto-creates the
#                                   folder) OR run Auto-Setup.
#   * STAGING_SUBFOLDER_UNRESPONSIVE — phase 2 timed out AFTER the
#                                   share was reachable. Subfolder
#                                   EXISTS on the server but the probe
#                                   cannot complete — typically an
#                                   antivirus real-time scan holding
#                                   the folder, a filter driver, or an
#                                   exclusive handle on a file inside.
#                                   Admin action is DIFFERENT from
#                                   MISSING: pause AV, close file
#                                   viewers, check exclusive handles.
#                                   Re-run Auto-Setup WILL NOT HELP.
#
# ─ 2026-04-23 follow-up (harsh review) ─
# MISSING and UNRESPONSIVE were initially FOLDED into a single status.
# The self-review flagged this as misleading: the two states demand
# DIFFERENT admin actions, and the folded message ("start the server
# app") actively misdirects in the UNRESPONSIVE case. They are now
# split into distinct statuses so the UI can surface the correct
# remediation for each.
#
# A seventh ``UNKNOWN`` exists only for unanticipated exceptions so
# the UI never crashes on a probe edge case.

class ShareProbeStatus(str, enum.Enum):
    """Classified outcome of a shared-staging-folder probe."""
    OK = "ok"
    NETWORK_UNREACHABLE = "network_unreachable"
    SHARE_NOT_FOUND = "share_not_found"
    CREDENTIALS_REJECTED = "credentials_rejected"
    STAGING_SUBFOLDER_MISSING = "staging_subfolder_missing"
    STAGING_SUBFOLDER_UNRESPONSIVE = "staging_subfolder_unresponsive"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ShareProbeResult:
    """Structured probe outcome.

    ``user_message`` is short and remediation-focused — safe to render
    directly in a dialog. ``technical_detail`` captures the underlying
    exception (or empty string on OK) for the log and bug reports.
    """
    status: ShareProbeStatus
    user_message: str
    technical_detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status is ShareProbeStatus.OK


_PROBE_USER_MESSAGES: dict[ShareProbeStatus, str] = {
    ShareProbeStatus.OK:
        'Shared folder: OK',
    ShareProbeStatus.NETWORK_UNREACHABLE:
        # 2026-04-23 honesty fix: the probe's timeout cannot
        # distinguish a truly unreachable server from an SMB
        # authentication negotiation that just ran past the budget.
        # Client-side evidence (Test-NetConnection succeeds but
        # non-interactive Path.exists times out while Explorer's
        # interactive open works after credential entry) proved both
        # paths collapse into the same ``UNCOperationTimeout`` in
        # phase 1. Message now covers BOTH causes plus the concrete
        # remediation for the auth case (open share in Explorer once
        # to cache credentials). The enum label is still
        # NETWORK_UNREACHABLE for backward compatibility with tests
        # and any downstream telemetry — renaming is deferred until
        # we have structured evidence from a real client probe.
        'The shared-folder probe did not finish within the time '
        'budget. This can mean one of two things:\n'
        '  1. Server / network / firewall: the server PC is off, '
        'the SMB service is stopped, or TCP port 445 is blocked '
        'along the path.\n'
        '  2. SMB authentication did not complete in time: Windows '
        'has no cached credentials for this server and the auth '
        'negotiation (Kerberos -> NTLM -> anonymous) ran past the '
        'probe\'s budget. Open the shared folder once in File '
        'Explorer, enter credentials when prompted, tick "Remember '
        'credentials", then retry — subsequent probes complete '
        'immediately once Windows has cached the credentials.',
    ShareProbeStatus.SHARE_NOT_FOUND:
        'The SMB share name was not found on the server. Verify the '
        'share name on the server (Get-SmbShare in PowerShell) '
        'matches what this client is configured to use.',
    ShareProbeStatus.CREDENTIALS_REJECTED:
        'Windows rejected the network credentials for the shared '
        'folder. Authenticate to the share once from this Windows '
        'session (open the share path in File Explorer and tick '
        '"Remember credentials"), then retry.',
    ShareProbeStatus.STAGING_SUBFOLDER_MISSING:
        'The staging subfolder does not exist inside the shared '
        'folder. Start the trademark server application on the '
        'server PC — it auto-creates this subfolder at startup. If '
        'you set up the share manually, run the first-run wizard\'s '
        '"Auto-Setup" button on the server.',
    ShareProbeStatus.STAGING_SUBFOLDER_UNRESPONSIVE:
        'The staging subfolder exists on the server but the probe '
        'could not complete in time. Likely an antivirus real-time '
        'scan holding the folder, a filter driver, or another '
        'process with an exclusive handle on a file inside. '
        'Pause the antivirus scan on that folder (or close any file '
        'viewers / indexers on the server) and retry. Restarting '
        'the server application will NOT help — the folder is '
        'already there.',
    ShareProbeStatus.UNKNOWN:
        'The shared-folder probe failed for an unexpected reason. '
        'See the application log for details.',
}


def probe_share_access_classified(
    unc_root: str | Path,
    *,
    timeout: float = 5.0,
) -> ShareProbeResult:
    """Run the same probe as ``probe_share_access`` and translate every
    outcome into a ``ShareProbeResult``. Never raises (besides
    fundamental programmer errors like ``TypeError`` on a non-path
    argument) — designed for UI code that wants a structured signal
    instead of a try/except chain.

    The classifier maps exceptions to enum values via ``isinstance``,
    so a future tweak to the exception MESSAGE wording cannot drift
    the classification. Phase context is encoded in the exception
    SUBCLASS, not in the string.
    """
    try:
        probe_share_access(unc_root, timeout=timeout)
    except UNCAuthenticationError as exc:
        # Windows rejected the SMB credentials. UNCAuthenticationError
        # is raised from ``_path_exists`` and bubbles through
        # ``_run_with_timeout`` / ``probe_share_access`` unchanged —
        # the classifier just needs to recognise the type.
        return ShareProbeResult(
            ShareProbeStatus.CREDENTIALS_REJECTED,
            _PROBE_USER_MESSAGES[ShareProbeStatus.CREDENTIALS_REJECTED],
            technical_detail=str(exc),
        )
    except ShareUnreachableError as exc:
        return ShareProbeResult(
            ShareProbeStatus.NETWORK_UNREACHABLE,
            _PROBE_USER_MESSAGES[ShareProbeStatus.NETWORK_UNREACHABLE],
            technical_detail=str(exc),
        )
    except ShareNotFoundError as exc:
        return ShareProbeResult(
            ShareProbeStatus.SHARE_NOT_FOUND,
            _PROBE_USER_MESSAGES[ShareProbeStatus.SHARE_NOT_FOUND],
            technical_detail=str(exc),
        )
    except StagingSubfolderMissingError as exc:
        # Subfolder does not exist — admin must create it (start server
        # app which auto-creates it, OR run Auto-Setup).
        return ShareProbeResult(
            ShareProbeStatus.STAGING_SUBFOLDER_MISSING,
            _PROBE_USER_MESSAGES[ShareProbeStatus.STAGING_SUBFOLDER_MISSING],
            technical_detail=f'{type(exc).__name__}: {exc}',
        )
    except StagingSubfolderProbeHangError as exc:
        # Subfolder EXISTS but the probe hung. Admin action is
        # DIFFERENT from MISSING — pause AV, close file viewers,
        # check exclusive handles. Re-starting the server would NOT
        # help because the folder is already there.
        return ShareProbeResult(
            ShareProbeStatus.STAGING_SUBFOLDER_UNRESPONSIVE,
            _PROBE_USER_MESSAGES[ShareProbeStatus.STAGING_SUBFOLDER_UNRESPONSIVE],
            technical_detail=f'{type(exc).__name__}: {exc}',
        )
    except Exception as exc:
        # Catch-all for unanticipated edge cases (config corruption,
        # OSError variants we do not recognise, programming bugs such
        # as TypeError/ValueError/AttributeError from a downstream
        # refactor, etc.).
        #
        # ─ KNOWN LIMITATION (2026-04-23 follow-up) ─
        # Programming errors (TypeError, ValueError, AttributeError)
        # are NOT re-raised — they are absorbed into UNKNOWN. Rationale
        # from the call-site audit: the only production caller is
        # ``_TestWorker.run()`` in first_run_dialog, which has NO
        # try/except around ``probe_client_connection``. A re-raise
        # here would propagate out of ``QThread.run()`` with the
        # ``done`` signal NEVER firing — the UI would stay stuck in
        # "Testing..." indefinitely. Swallow + log is the less-bad
        # option; a crashed worker with a frozen UI is worse than a
        # "safe" UNKNOWN message with a loud log line.
        #
        # The log level is ``error`` (not ``warning``) with
        # ``exc_info=True`` so the full traceback reaches Sentry +
        # the local log file. Chronic UNKNOWN spikes in production
        # are a signal to either (a) classify a new exception type or
        # (b) audit the worker to add try/except so this branch can
        # be upgraded to re-raise.
        #
        # TRIPWIRE FOR FUTURE WORK: if ``_TestWorker.run()`` (and any
        # future worker that calls ``probe_share_access_classified``)
        # is audited to wrap the call in try/except that emits the
        # error via signal, THIS branch can be tightened to re-raise
        # programming errors — that will surface dev-introduced bugs
        # immediately instead of after a user complaint.
        logger.error(
            'probe_share_access_classified: unclassified failure '
            '(%s) — see KNOWN LIMITATION in source',
            type(exc).__name__,
            exc_info=True,
        )
        return ShareProbeResult(
            ShareProbeStatus.UNKNOWN,
            _PROBE_USER_MESSAGES[ShareProbeStatus.UNKNOWN],
            technical_detail=f'{type(exc).__name__}: {exc}',
        )
    return ShareProbeResult(
        ShareProbeStatus.OK,
        _PROBE_USER_MESSAGES[ShareProbeStatus.OK],
    )


class UNCAuthenticationError(PermissionError):
    """Raised when Windows rejects the configured UNC / SMB credentials."""


def _run_with_timeout(
    fn: Callable[[], _T], *, timeout: float, label: str,
) -> _T:
    """Run ``fn`` on a throwaway thread with a wall-clock deadline.

    Motivation: every call that touches a ``\\\\server\\share\\...``
    path goes through the OS's SMB redirector. When the share is
    unreachable (server down, LAN cable out, Wi-Fi roaming), that
    redirector can block the caller for tens of seconds before the
    underlying TCP layer surfaces an error. On the GUI thread that
    translates to a frozen window and an angry user.

    This helper runs the call on a worker thread and raises
    :class:`UNCOperationTimeout` if it does not finish in ``timeout``
    seconds. The worker is NOT forcibly killed — Python cannot stop a
    thread blocked in a C-level syscall — but the caller returns
    promptly so the UI stays responsive. The orphan thread unblocks
    on its own when the OS eventually times out the SMB call.

    Do NOT use ``with ThreadPoolExecutor(...) as pool``: the context
    manager calls ``shutdown(wait=True)`` on exit, which re-blocks the
    caller on the very thread we just timed out. We explicitly pass
    ``wait=False`` so the executor drains in the background.
    """
    pool = concurrent.futures.ThreadPoolExecutor(
        max_workers=1, thread_name_prefix=f"unc-{label}",
    )
    future = pool.submit(fn)
    try:
        try:
            return future.result(timeout=timeout)
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise UNCOperationTimeout(
                f"UNC operation {label!r} did not finish within "
                f"{timeout:.1f}s — the server or SMB share is "
                f"unreachable. Check the network / file-server status."
            )
    finally:
        # Non-blocking shutdown: the worker thread (if still running)
        # will be cleaned up by the Python GC once the blocking syscall
        # finally returns. Using ``wait=True`` here would defeat the
        # whole point of the timeout.
        pool.shutdown(wait=False)


# ──────────────────────────────────────────────────────────────────
# 2026-04-23 — WinError code coverage for SMB credential rejection
# ──────────────────────────────────────────────────────────────────
# Codes are the UNAMBIGUOUS "Windows rejected the caller's SMB
# identity at authentication time" signals. Each entry is a Microsoft
# SYSTEM error code (System Error Codes > 1, 2, 3, 4, 6, 7 series).
#
# CONSERVATIVE DECISION — WinError 5 (ERROR_ACCESS_DENIED) is
# INTENTIONALLY EXCLUDED. It is ambiguous: it fires both for
# "Windows rejected your credentials" AND for "login succeeded but
# the share ACL denied you". Mapping 5 → CREDENTIALS_REJECTED would
# misdiagnose legitimate ACL issues, telling the user to re-enter
# credentials when the real fix is to ask the server admin to grant
# access to the share. A future SHARE_ACL_DENIED status could cover
# the 5 case explicitly — not in scope for this fix.
_UNC_AUTH_WINERRORS: frozenset[int] = frozenset({
    86,    # The specified network password is not correct.
    1326,  # Logon failure: unknown user name or bad password.
    1327,  # Logon failure: account restriction.
    1331,  # Logon failure: account currently disabled.
})


def _is_unc_auth_error(exc: BaseException) -> bool:
    """True when ``exc`` means Windows rejected the SMB credentials.

    ─ KNOWN LIMITATION (2026-04-23) ─
    The text-matching fallback below covers the three English error
    strings Microsoft emits for the codes in ``_UNC_AUTH_WINERRORS``.
    On non-English Windows (Arabic, Chinese, Spanish, etc.) the OS
    returns localized strings that these substrings DO NOT match.
    Detection on non-English systems relies on the ``winerror`` code
    alone — which is usually present on ``OSError`` raised from SMB
    calls, so detection still works in the common path.
    Failure mode: a non-English Windows where the OS loses the
    ``winerror`` attribute (rare, but seen with some wrapper layers)
    will classify a credentials error as ``UNKNOWN`` instead of
    ``CREDENTIALS_REJECTED``.

    TRIPWIRE FOR FUTURE WORK: if support reports ``UNKNOWN`` share-
    probe failures on non-English Windows systems, add the localized
    strings here — or switch the detection to check ``winerror``
    first and fall back to a finally-localized enumeration.
    """
    winerror = getattr(exc, "winerror", None)
    if isinstance(winerror, int) and winerror in _UNC_AUTH_WINERRORS:
        return True
    text = str(exc).lower()
    return (
        "user name or password is incorrect" in text
        or "network password is not correct" in text
        or "logon failure" in text
    )


def _wrap_unc_auth_error(path_hint: str | Path, exc: BaseException) -> UNCAuthenticationError:
    """Return a user-actionable SMB credential error for ``path_hint``."""
    target = str(path_hint)
    return UNCAuthenticationError(
        f'Cannot access the shared staging folder "{target}". '
        'Windows rejected the network credentials for this SMB share. '
        'Open the folder in Explorer, sign in with the server-PC account, '
        'tick "Remember credentials", then retry.'
    )


def _path_exists(path: str | Path, *, auth_path: str | Path | None = None) -> bool:
    """Return True iff ``path`` exists; raise ``UNCAuthenticationError`` on
    SMB credential rejection.

    ──────────────────────────────────────────────────────────────────
    2026-04-23 A+D-lite fix — use .stat() instead of .exists()
    ──────────────────────────────────────────────────────────────────
    Pre-fix this function called ``candidate.exists()``. In
    Python 3.12+, ``Path.exists()`` catches every ``OSError`` subclass
    internally and returns False (see PEP-related changelog). That
    made the ``except OSError`` below a DEAD branch for the common
    failure paths — including fast SMB credential rejection
    (``WinError 1326``). The OSError was swallowed, `.exists()`
    returned False, and the caller raised ``ShareNotFoundError``,
    which the classifier labelled ``SHARE_NOT_FOUND``.

    That was a production-impact misclassification: a user with bad
    cached SMB credentials saw "Verify the share name on the server"
    when the real remediation was "open the share in Explorer to
    cache new credentials".

    Post-fix we call ``candidate.stat()`` directly. ``stat`` RAISES
    the OSError (preserving winerror etc.) and our ``except`` branch
    now actually runs:
      * Auth errors (WinError 86/1326/1327/1331 or English text
        fallback) -> ``UNCAuthenticationError`` -> classifier maps
        to ``CREDENTIALS_REJECTED`` (the intended behaviour all
        along).
      * Non-auth OSErrors (WinError 53 DNS, 67 bad-net-name,
        WinError 2 file-not-found, WinError 5 access-denied, etc.)
        -> return False. This preserves the PRE-3.12 behavioural
        contract of ``.exists()`` so existing callers
        (``probe_share_access`` raising ``ShareNotFoundError`` on
        False) keep working unchanged.

    The scope is intentionally narrow (A+D-lite per the review
    discussion): widening classification for DNS vs. bad-net-name
    vs. ACL-denied is deferred until we have evidence that
    distinguishing them in the UI helps support. The current
    priority is the fast-auth-fail case, which this change fully
    closes.
    """
    candidate = Path(path)
    try:
        candidate.stat()
        return True
    except OSError as exc:
        if _is_unc_auth_error(exc):
            raise _wrap_unc_auth_error(auth_path or candidate, exc) from exc
        # Non-auth OSError (53 DNS, 67 bad-net-name, 2 not-found,
        # 5 access-denied, ...): mimic the pre-3.12 ``Path.exists()``
        # return-False contract so probe_share_access's downstream
        # logic (ShareNotFoundError / StagingSubfolderMissingError)
        # keeps working unchanged. Widening the classifier to treat
        # these differently is out of scope for this fix.
        return False


# ── Lazy config loaders ─────────────────────────────────────────────────
def _get_config() -> tuple[str, str] | None:
    """Returns (staging_unc, staging_local) or None if not configured."""
    try:
        from utils import app_config
        if not app_config.exists():
            return None
        return app_config.get_staging_paths()
    except Exception:
        return None


# UPLD-01 FIX (2026-04-22) — user-reported incident: a client saw
# "UNC operation 'stage-atomic-promote' did not finish within 10.0s".
# The pre-fix timeout was hardcoded at the _run_with_timeout call site
# and could not be tuned without a code release. Observability on the
# stage_promote log line (mkdir_ms/marker_ms/rename_ms) showed the
# rename_ms crossing 10 000 on a slow/VPN connection or during an AV
# scan of a large staging directory. Making the timeout configurable
# lets operators raise it per-deployment without waiting for a patch.
#
# Default stays at the historic 10 s so existing deployments keep
# their current behaviour; only those hitting the timeout need to
# raise it.
_STAGE_PROMOTE_TIMEOUT_MIN_SECONDS: float = 1.0
_STAGE_PROMOTE_TIMEOUT_MAX_SECONDS: float = 300.0
_STAGE_PROMOTE_TIMEOUT_DEFAULT_SECONDS: float = 10.0


def _get_stage_promote_timeout() -> float:
    """Read the staging ``stage-atomic-promote`` timeout from app_config.

    Clamped to ``[_STAGE_PROMOTE_TIMEOUT_MIN_SECONDS,
    _STAGE_PROMOTE_TIMEOUT_MAX_SECONDS]`` so an operator typo (0, -5,
    or 9999) cannot brick uploads or hang the UI forever. Falls back
    to the documented default if the config is missing, unreadable,
    or non-numeric — staging must never fail because of a diagnostic
    knob.
    """
    try:
        from utils import app_config
        raw = app_config.get(
            "staging_promote_timeout_seconds",
            _STAGE_PROMOTE_TIMEOUT_DEFAULT_SECONDS,
        )
        value = float(raw)
    except Exception as exc:
        logger.warning(
            "upload_staging: could not read staging_promote_timeout_seconds "
            "(%s) — using default %.1fs",
            exc, _STAGE_PROMOTE_TIMEOUT_DEFAULT_SECONDS,
        )
        return _STAGE_PROMOTE_TIMEOUT_DEFAULT_SECONDS
    if value < _STAGE_PROMOTE_TIMEOUT_MIN_SECONDS:
        logger.warning(
            "upload_staging: staging_promote_timeout_seconds=%.3f below "
            "minimum %.1fs — clamping",
            value, _STAGE_PROMOTE_TIMEOUT_MIN_SECONDS,
        )
        return _STAGE_PROMOTE_TIMEOUT_MIN_SECONDS
    if value > _STAGE_PROMOTE_TIMEOUT_MAX_SECONDS:
        logger.warning(
            "upload_staging: staging_promote_timeout_seconds=%.3f above "
            "maximum %.1fs — clamping",
            value, _STAGE_PROMOTE_TIMEOUT_MAX_SECONDS,
        )
        return _STAGE_PROMOTE_TIMEOUT_MAX_SECONDS
    return value


# ─────────────────────────────────────────────────────────────────────────
# UPLD-02 Step 1 constant — race close-window for timeout-during-rename.
# ─────────────────────────────────────────────────────────────────────────
# After ``_run_with_timeout`` raises ``UNCOperationTimeout``, the orphan
# closure may still be inside ``os.rename``. MoveFileEx on a same-volume
# SMB share typically completes within tens of ms once the first packet
# returns; giving the closure this grace window to flip
# ``_promotion_done`` — and/or produce ``unc_dir`` on disk — lets us
# distinguish "timeout fired AFTER a successful rename" from "rename
# truly hung / share unreachable" without a fresh probe round-trip.
#
# 500 ms is intentionally short: the caller is already past its budget,
# the UI has already been told it will take a moment, and blocking for
# longer just pushes the failure dialog further into the future.
_PROMOTION_GRACE_SECONDS: float = 0.5


# ─────────────────────────────────────────────────────────────────────────
# UPLD-02 Step 2 — pending-orphan registry
# ─────────────────────────────────────────────────────────────────────────
# When the race in Step 1 can NOT be resolved in the grace window
# (rename still in-flight at the end of the wait), we raise and return
# to the caller. The orphan thread may then complete the rename and
# leave a ghost ``<uuid>/<uuid>.lock`` directory on the share. The
# server-side ``cleanup_orphans`` sweep catches these at its
# configured TTL (1 h by default), but that is slow.
#
# The registry below lets the NEXT ``stage_for_upload`` call on this
# process opportunistically rmtree any UUIDs it registered but never
# confirmed promoted. Drain cost is bounded (total budget, per-UUID
# budget) so a permanently-unreachable share cannot stall the next
# upload attempt. The registry is capped to keep memory finite under
# pathological failure bursts — beyond the cap, old entries fall back
# to the server-side sweeper.
_pending_orphans_lock = threading.Lock()

# Each entry is ``(uuid_hex, unc_root, registered_monotonic_ts)``. The
# timestamp is the output of ``time.monotonic()`` at registration time —
# used by the drain function to skip entries whose orphan thread may
# still be mid-syscall (UPLD-02 follow-up: drain-vs-active-orphan race).
_pending_orphans: list[tuple[str, str, float]] = []

# Cap: realistically users see one timeout per outage event; 100 covers
# a pathological Retry loop without unbounded growth.
_PENDING_ORPHANS_CAP: int = 100

# Total drain budget per ``stage_for_upload`` call. Blocking the caller
# too long on drain defeats the point — the real stage is what they
# asked for. Each pending entry gets a shorter slice of this budget.
_DRAIN_TOTAL_BUDGET_SECONDS: float = 2.0
_DRAIN_PER_ORPHAN_SECONDS: float = 1.0

# ─────────────────────────────────────────────────────────────────────────
# UPLD-02 follow-up (2026-04-22) — age-gate for pending-orphan drain
# ─────────────────────────────────────────────────────────────────────────
# The outer ``_run_with_timeout`` does NOT kill the orphan thread; the
# thread may still be blocked in ``os.rename`` for well past the
# ``stage_promote_timeout_seconds`` wall-clock budget. If a fresh
# ``stage_for_upload`` call arrives BEFORE the orphan has finished
# (common on a Cancel-and-Retry user flow), blindly rmtree-ing the
# orphan's in-progress directory could race against the in-flight
# rename — best case ``shutil.rmtree`` raises ERROR_SHARING_VIOLATION
# and we log; worst case we delete state the orphan is about to
# promote, leaving the user's eventual ghost in an even more confusing
# half-state.
#
# The age-gate below is the mitigation: entries younger than
# ``_PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS`` are LEFT in the registry
# for the next drain cycle. By that point the OS SMB redirector has
# typically given up on the hung syscall (Windows default is ~30 s
# for SMB 2/3 disconnects), so the orphan thread is no longer mid-op
# and rmtree is safe.
_PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS: float = 45.0

# NOTE: the module-level ``_INPROGRESS_PREFIX`` +
# ``_INPROGRESS_ORPHAN_TTL_SECONDS`` constants are defined lower in this
# file (alongside ``cleanup_orphans``). The drain helper references them
# lazily at call time, so the top-to-bottom order is fine.


def _register_pending_orphan(uuid_hex: str, unc_root: str) -> None:
    """Record a UUID whose ``stage-atomic-promote`` timed out WITHOUT
    observable proof of promotion on disk. A later ``stage_for_upload``
    call drains these — see ``_drain_pending_orphans``.

    FIFO-capped: if the registry is full we drop the oldest entry and
    accept that the server-side sweeper will eventually catch it.

    Each entry stamps the registration moment via ``time.monotonic()``
    so the drain can refuse to touch an entry whose orphan thread may
    still be mid-syscall (see ``_PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS``).
    """
    if not uuid_hex:
        return
    import time as _tm
    now = _tm.monotonic()
    with _pending_orphans_lock:
        if len(_pending_orphans) >= _PENDING_ORPHANS_CAP:
            _pending_orphans.pop(0)
        _pending_orphans.append((uuid_hex, unc_root, now))


def _drain_one_orphan(unc_root: Path, uuid_hex: str) -> bool:
    """Best-effort rmtree of both the quarantine dir and the final dir
    for one pending UUID under the given share root. Returns True iff
    at least one path was actually removed (i.e. a ghost was found).
    """
    any_removed = False
    for name in (f"{_INPROGRESS_PREFIX}{uuid_hex}", uuid_hex):
        path = unc_root / name
        try:
            if path.exists():
                shutil.rmtree(path, ignore_errors=True)
                any_removed = True
        except Exception as exc:
            logger.debug(
                "stage drain: rmtree %s raised: %s", path, exc,
            )
    return any_removed


def _drain_pending_orphans() -> int:
    """Bounded, best-effort cleanup of orphan UUIDs registered by
    previous timed-out calls. Called at ``stage_for_upload`` entry.

    Each entry is given up to ``_DRAIN_PER_ORPHAN_SECONDS`` on a worker
    thread via ``_run_with_timeout``; an unreachable share times out
    quickly and we move on. A permanently-unreachable share simply
    returns 0 and the registry stays; entries are dropped when the
    cap is reached OR on the next stage call if the share is back.

    Age-gate (UPLD-02 follow-up): entries younger than
    ``_PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS`` are LEFT in the registry
    untouched. Rationale: the outer ``_run_with_timeout`` does not kill
    the orphan thread, so a recently-registered UUID may still be
    inside ``os.rename`` on a hung SMB redirector. Rmtree-ing its
    in-progress directory then would race the ongoing rename. Waiting
    out the Windows SMB disconnect window (~30 s) before touching the
    state gives the orphan thread time to either complete (success
    case — nothing to clean) or unblock with an error (failure case —
    safe to clean).

    Returns the number of ghost directories actually removed.
    """
    import time as _time
    now = _time.monotonic()
    with _pending_orphans_lock:
        snapshot: list[tuple[str, str, float]] = list(_pending_orphans)

    if not snapshot:
        return 0

    cleaned = 0
    remaining_budget = _DRAIN_TOTAL_BUDGET_SECONDS
    for entry in snapshot:
        uuid_hex, unc_root, registered_ts = entry
        age = now - registered_ts
        if age < _PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS:
            # Too young: the orphan thread may still be mid-syscall.
            # Rmtree now would race — leave it for the next drain cycle.
            # Not logged at INFO because this is the expected common case
            # on Retry-within-seconds flows; debug-only keeps the signal
            # clean for actual ghost reaping.
            logger.debug(
                "stage drain: %s skipped (age %.1fs < %.1fs min — "
                "orphan thread may still be active)",
                uuid_hex, age, _PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS,
            )
            continue
        if remaining_budget <= 0:
            break
        root = Path(unc_root)
        per_orphan_budget = min(_DRAIN_PER_ORPHAN_SECONDS, remaining_budget)
        t0 = _time.monotonic()
        try:
            found = _run_with_timeout(
                lambda r=root, u=uuid_hex: _drain_one_orphan(r, u),
                timeout=per_orphan_budget,
                label="stage-drain",
            )
        except UNCOperationTimeout:
            # Share too slow right now — leave the entry in the registry
            # and let the next call retry. Budget-spend is already
            # accounted for via the elapsed subtraction below.
            logger.debug(
                "stage drain: %s skipped (share slow/unreachable)",
                uuid_hex,
            )
            remaining_budget -= (_time.monotonic() - t0)
            continue
        except Exception as exc:
            logger.debug("stage drain: %s raised unexpected %s", uuid_hex, exc)
            remaining_budget -= (_time.monotonic() - t0)
            continue

        # The check completed within budget. Remove the entry from the
        # registry regardless of whether we actually found a ghost —
        # absence means the orphan closure either raised (no leak) or
        # is still blocked (will be caught by the 1 h server sweeper);
        # either way, further spins on this entry are wasted.
        with _pending_orphans_lock:
            try:
                _pending_orphans.remove(entry)
            except ValueError:
                pass

        if found:
            cleaned += 1
            logger.info(
                "stage drain: reaped ghost for %s under %s (age %.1fs)",
                uuid_hex, unc_root, age,
            )
        remaining_budget -= (_time.monotonic() - t0)
    return cleaned


def _reset_pending_orphans_for_tests() -> None:
    """Test-only hook to reset the module-global registry between cases."""
    with _pending_orphans_lock:
        _pending_orphans.clear()


# ─────────────────────────────────────────────────────────────────────────
# UPLD-02 Step 3 — SMB transient retry for operations inside the closure
# ─────────────────────────────────────────────────────────────────────────
# The outer ``_run_with_timeout`` catches the "blocks forever" failure
# mode (SMB redirector waiting for an unreachable server). It does NOT
# catch the "raises quickly with OSError" mode that Windows surfaces
# when an AV scanner holds a brief oplock on a file right after
# creation, or when the share returns ERROR_SHARING_VIOLATION during a
# concurrent scan. The symptom there is an immediate PermissionError /
# OSError, not a hang.
#
# ``modules/file_manager._unlink_with_smb_retry`` (Issue 016 FIX, 2026-
# 04-18) solved the same class of transient failure for cleanup unlinks
# with a 3-attempt exponential back-off. The helper below generalises
# the same discipline to the write_text and os.rename inside
# ``_create_marked_and_promote`` so one stray AV scan does not fail the
# whole staging call.
#
# Scope: only ``write_text`` and ``os.rename`` are wrapped. ``mkdir`` is
# NOT wrapped — retrying mkdir after an ambiguous first attempt would
# have to swallow ``FileExistsError`` and treat it as "previous attempt
# succeeded", which is a semantic landmine on SMB where the first
# attempt may have PARTIALLY created state (no known real case, but the
# retry cost outweighs any gain).
#
# Budget: 3 attempts with 0.1 s + 0.3 s back-off = 0.4 s MAX spent in
# retry sleep. Well below the 10 s outer wall-clock budget so retries
# never starve the main attempt.
_SMB_RETRY_ATTEMPTS: int = 3
_SMB_RETRY_INITIAL_DELAY_S: float = 0.1


def _smb_op_with_retry(
    op: Callable[[], _T], *, label: str,
    attempts: int = _SMB_RETRY_ATTEMPTS,
    initial_delay_s: float = _SMB_RETRY_INITIAL_DELAY_S,
    metrics: dict | None = None,
    auth_path: str | Path | None = None,
) -> _T:
    """Run ``op`` with short exponential back-off on SMB-transient errors.

    Retries ``(PermissionError, OSError)`` only — those are the
    documented transient surfaces on Windows SMB for AV oplock / share-
    violation collisions. Re-raises the last exception once ``attempts``
    is exhausted (NOT a bool-return like ``_unlink_with_smb_retry``,
    because the caller's outer F-09 race-cleanup branch needs the
    original exception class + message for the ``isinstance(exc,
    UNCOperationTimeout)`` branch decision — wrapping that in a bool
    would silently route all retry-exhaustion failures through the
    "unknown exception" path).

    Optional ``metrics`` dict — when provided, on a non-first-attempt
    SUCCESS we increment ``metrics['retries']`` by the number of
    retried attempts. Callers that thread a shared timings dict in can
    observe how much of the wall-clock budget was spent on retries
    without having to wrap every call site with a counter.
    """
    import time as _tm
    last_exc: BaseException | None = None
    for attempt in range(attempts):
        try:
            result = op()
            if metrics is not None and attempt > 0:
                metrics['retries'] = int(metrics.get('retries', 0) or 0) + attempt
            return result
        except (PermissionError, OSError) as exc:
            last_exc = exc
            if _is_unc_auth_error(exc):
                raise _wrap_unc_auth_error(auth_path or label, exc) from exc
            if attempt >= attempts - 1:
                break
            delay = initial_delay_s * (2 ** attempt)
            logger.debug(
                "stage %s: attempt %d/%d raised %s — retrying after %.2fs",
                label, attempt + 1, attempts,
                type(exc).__name__, delay,
            )
            _tm.sleep(delay)
    # Unreachable unless we actually raised; mypy-friendly:
    assert last_exc is not None
    raise last_exc


# F-010 (audit fix): bounded variant of _path_exists used by the
# stage_for_upload recovery branch. The unbounded _path_exists above
# blocks for the OS-level SMB timeout (30-60 s on Windows defaults)
# when the share is unreachable — which is the canonical reason the
# outer _run_with_timeout fired in the first place. Wrapping each
# recovery probe in a 1 s budget caps the recovery-branch latency at
# roughly 3 s instead of 90+ s, restoring the wall-clock budget the
# operator-tunable staging_promote_timeout_seconds was advertised to
# guarantee. UNCAuthenticationError still bubbles out unchanged
# (we only swallow UNCOperationTimeout) so the auth-path reroute the
# existing F-9 tests pin remains intact.
_RECOVERY_PROBE_TIMEOUT_SECONDS: float = 1.0


def _path_exists_bounded(
    path: str | Path,
    *,
    timeout: float = _RECOVERY_PROBE_TIMEOUT_SECONDS,
    label: str = "recovery-probe",
    auth_path: str | Path | None = None,
) -> bool:
    """Bounded ``_path_exists`` for the post-timeout recovery branch.

    Returns False when the underlying probe hits ``UNCOperationTimeout``
    (the share is hung) — caller treats that as "not promoted" so the
    pending-orphan registry catches the in-flight rename and the
    original exception is re-raised promptly.

    Other exception classes (``UNCAuthenticationError``, generic
    ``OSError`` re-raised by ``_path_exists``) bubble out unchanged so
    the auth-error pass-through behaviour pinned by
    ``test_stage_for_upload_timeout_path_preserves_unc_auth_root_cause``
    keeps working.
    """
    try:
        return _run_with_timeout(
            lambda: _path_exists(path, auth_path=auth_path),
            timeout=timeout,
            label=label,
        )
    except UNCOperationTimeout:
        return False


def _is_client_mode() -> bool:
    try:
        from utils import app_config
        return app_config.exists() and app_config.role() == "client"
    except Exception:
        return False


# ── Path helpers (R5-3) ─────────────────────────────────────────────────
def _normcase(p: str) -> str:
    # UP-01 FIX (2026-04-17): ``os.path.realpath`` normalises the UNC
    # prefix variants that ``abspath`` leaves intact. On Windows,
    # ``\\?\UNC\server\share\x`` and ``\\server\share\x`` are the same
    # physical path but ``abspath`` preserved the literal form, so the
    # old ``startswith`` check could answer wrongly either way depending
    # on which form each side used. ``realpath`` collapses them to a
    # single canonical string and also follows symlinks, giving us the
    # same containment semantics as ``path_safety.assert_inside``.
    return os.path.normcase(os.path.realpath(os.path.abspath(p)))


def _is_under(child: str, parent: str) -> bool:
    """True if ``child`` is inside ``parent`` with a proper directory boundary.

    BUG-08 FIX: the previous ``startswith(_normcase(local))`` accepted a
    sibling path whose name began with the same literal prefix (e.g.
    ``C:\\staging_backup\\x`` was judged "inside" ``C:\\staging``). By
    checking for either an exact match or a separator-terminated prefix we
    enforce the directory boundary that ``startswith`` ignores.

    UP-01 FIX (2026-04-17): both sides run through ``realpath`` via
    ``_normcase``, so UNC prefix variants (long-path form vs classic
    form) no longer produce false negatives.
    """
    child_norm = _normcase(child)
    parent_norm = _normcase(parent)
    if child_norm == parent_norm:
        return True
    prefix = parent_norm if parent_norm.endswith(os.sep) else parent_norm + os.sep
    return child_norm.startswith(prefix)


def is_already_staged(path: str | Path) -> bool:
    """True if `path` is already inside the staging tree (R5-3 case-insensitive)."""
    cfg = _get_config()
    if cfg is None:
        return False
    _unc, local = cfg
    return _is_under(str(path), local)


def _to_unc_path(server_local_path: str) -> str:
    """Convert a server-local staging path to its UNC equivalent for client I/O."""
    cfg = _get_config()
    if cfg is None:
        raise RuntimeError("Staging not configured")
    unc, local = cfg
    if not _is_under(server_local_path, local):
        raise ValueError(f"Path is not under staging_local: {server_local_path}")
    suffix = os.path.abspath(server_local_path)[len(os.path.abspath(local)):]
    suffix = suffix.lstrip("\\/")
    return os.path.join(unc, suffix)


def probe_share_access(unc_root: str | Path, *, timeout: float = 5.0) -> None:
    """Best-effort preflight for SMB reachability / credentials.

    This is intentionally read-only: it proves the share is reachable
    and that Windows accepts the current credentials, but it does NOT
    create probe files/directories. The real write-path is still
    ``stage_for_upload()``.

    KNOWN LIMITATION:
    This probe verifies read access to the SMB share, but does NOT
    guarantee write access to the staging directory itself (for
    example: ACL drift on a subfolder, quota exhaustion, or a later
    create/rename failure on the target path).

    TRIPWIRE FOR FUTURE WORK:
    If users report "Test Connection passed but import still fails"
    cases that point to write-only errors, add an OPTIONAL write probe
    (create/delete a temp file) with careful side-effect handling.

    ──────────────────────────────────────────────────────────────────
    2026-04-23 FIX — two-phase probe for accurate error classification
    ──────────────────────────────────────────────────────────────────
    Pre-fix, a single ``_path_exists`` call on ``unc_root`` was used.
    When the subfolder (``_staging``) was missing but the SMB share
    itself was reachable, Windows' cold SMB handshake (credential
    negotiation + tree-connect to the share) could push the combined
    lookup past the 5 s budget and the probe raised "Cannot reach the
    shared staging folder ... network / file-server status" — a
    MISLEADING diagnosis because the share WAS reachable; only the
    subfolder was absent.

    The new flow probes in two phases:

      1. Parent share (e.g. ``\\\\server\\TMFiles``) — confirms network,
         SMB port, credentials, tree-connect. This is the slow phase
         on cold contact; if it times out, the original
         "unreachable / network issue" error stands.
      2. Target subfolder (e.g. ``\\\\server\\TMFiles\\_staging``) —
         runs ONLY if phase 1 succeeded. A missing subfolder now
         produces a dedicated message pointing at the real cause
         ("staging subfolder missing — start the server app on <host>
         or run Auto-Setup") instead of blaming the network.

    Each phase keeps its own ``timeout`` budget; the worst-case wall
    time is therefore 2× ``timeout`` for a valid share with a missing
    subfolder, but the common happy-path (both phases hit cache) is
    well under a second.
    """
    unc_root = Path(unc_root)
    parent = unc_root.parent

    # ─ Phase 1: parent share reachability (network + SMB + creds) ─
    #
    # Skip phase 1 if the path has no meaningful parent — e.g. the
    # caller passed the share root directly, so ``parent`` would point
    # above the share and the probe would be nonsensical. On Windows
    # UNC paths, ``Path('\\\\server\\share').parent`` is
    # ``\\\\server\\share`` itself (or a drive anchor) — we detect that
    # and collapse to the single-phase behaviour.
    _has_distinct_parent = (
        str(parent) != str(unc_root)
        and len(parent.parts) >= len(Path('\\\\server\\share').parts)
    )
    if _has_distinct_parent:
        try:
            parent_exists = _run_with_timeout(
                lambda: _path_exists(parent, auth_path=unc_root),
                timeout=timeout,
                label="share-root-probe",
            )
        except UNCOperationTimeout as exc:
            # 2026-04-23: classify as ShareUnreachableError so the
            # ``probe_share_access_classified`` wrapper can map it to
            # ``ShareProbeStatus.NETWORK_UNREACHABLE`` without parsing
            # the message text. Subclass of UNCOperationTimeout →
            # existing ``except RuntimeError:`` handlers still match.
            raise ShareUnreachableError(
                f'Cannot reach the SMB share "{parent}" within '
                f'{timeout:.1f}s. Check the network / file-server '
                f'status (the server PC may be off, the SMB service '
                f'stopped, or TCP 445 blocked by a firewall).'
            ) from exc
        if not parent_exists:
            # Subclass of FileNotFoundError → existing handlers match.
            raise ShareNotFoundError(
                f'The SMB share "{parent}" does not exist or is not '
                f'visible from this client. Verify the share name '
                f'matches the server\'s configuration.'
            )

    # ─ Phase 2: target subfolder existence ─
    #
    # At this point the parent share is reachable. If the subfolder
    # itself is missing we raise a SPECIFIC message — pre-fix this
    # case was misdiagnosed as a network timeout.
    try:
        exists = _run_with_timeout(
            lambda: _path_exists(unc_root, auth_path=unc_root),
            timeout=timeout,
            label="staging-subfolder-probe",
        )
    except UNCOperationTimeout as exc:
        # Rare: parent was reachable but subfolder lookup still timed
        # out (filter driver, AV scan on the subfolder). Distinct
        # type so the classifier can show "AV / handle held" instead
        # of "server unreachable".
        raise StagingSubfolderProbeHangError(
            f'Cannot reach the shared staging folder "{unc_root}" '
            f'within {timeout:.1f}s after the share "{parent}" was '
            f'reachable. The server may be scanning the folder '
            f'(antivirus) or holding an exclusive handle on it.'
        ) from exc
    if not exists:
        raise StagingSubfolderMissingError(
            f'The staging subfolder "{unc_root.name}" does not exist '
            f'inside the share "{parent}". Start the trademark '
            f'server application on the server PC (it auto-creates '
            f'this folder at startup), OR run the first-run wizard\'s '
            f'"Auto-Setup" button on the server.'
        )


# ── Public API ──────────────────────────────────────────────────────────
def stage_for_upload(
    local_path: str | Path,
    *,
    progress_callback: Callable[[int, int], None] | None = None,
) -> str:
    """Copy `local_path` into the staging directory.

    Returns the SERVER-LOCAL path the server will use (e.g.
    ``C:\\TrademarkFiles\\_staging\\<uuid>\\<filename>``).

    Server-mode no-op: returns the original path string unchanged.
    """
    local_path = Path(local_path)
    if not _is_client_mode():
        # Server mode (or standalone): pass-through.
        return str(local_path)

    if is_already_staged(local_path):
        # Already in the staging tree (e.g. wizard's explicit stage). Pass through.
        return str(local_path)

    # UPLD-02 Step 2 (2026-04-22): opportunistically drain pending orphans
    # left by previous timed-out calls. Bounded budget (~2 s total) so a
    # permanently-unreachable share cannot stall the new attempt — the
    # drain itself uses ``_run_with_timeout`` per-entry and gives up on
    # slow paths. A user who cancelled the previous wizard and came back
    # reaps their own ghosts before the server-side 1 h sweeper would.
    try:
        _drain_pending_orphans()
    except Exception as _drain_exc:
        # Drain is opportunistic; its failure must never block the real
        # stage operation that the user explicitly asked for.
        logger.debug(
            "stage_for_upload: orphan drain raised (%s) — ignoring and "
            "proceeding with stage", _drain_exc,
        )

    cfg = _get_config()
    if cfg is None:
        raise RuntimeError("Staging not configured")
    unc, local = cfg

    # Batch 08 / Snake.md 7.1 / 7.3: sanitise the source filename before
    # it joins the staging path. A hostile client could otherwise send
    # ``CON`` / ``evil..pdf.`` / ``..\\break`` and create undeletable or
    # out-of-folder files on the server's share.
    from utils.path_safety import sanitize_user_filename, UnsafeFilenameError, assert_inside
    try:
        safe_name = sanitize_user_filename(local_path.name)
    except UnsafeFilenameError as exc:
        raise RuntimeError(
            f'stage_for_upload: unsafe source filename {local_path.name!r}: {exc}'
        ) from exc

    sub = uuid.uuid4().hex
    unc_dir = Path(unc) / sub
    local_dir = Path(local) / sub
    marker_unc = unc_dir / f"{sub}.lock"
    # ─────────────────────────────────────────────────────────────────────
    # hardening Phase 4 (2026-04-18) — rename-based atomic staging.
    #
    # analysis/002 shrunk the mkdir/marker race from ~100 ms to microseconds
    # by running ``mkdir`` and ``write_text`` as one unit. That is NOT true
    # atomicity: a SIGKILL delivered BETWEEN those two calls still leaves
    # an unmarked directory on disk (the mtime fallback in cleanup_orphans
    # handles it after ``max_age_seconds`` — eventual consistency, not
    # atomicity).
    #
    # This phase closes the SIGKILL gap by building the staging directory
    # under a hidden prefix (``.inprogress_<uuid>/``), writing the marker
    # inside it, and ONLY THEN atomically renaming to the final
    # ``<uuid>/`` name. ``os.rename`` on the same volume is atomic on
    # Windows (``MoveFileEx``) and on POSIX — the SMB share is a single
    # volume, so the rename semantics hold.
    #
    # Invariants after this block:
    #   * Before rename — ``.inprogress_<uuid>/`` may exist. It matches
    #     neither the uuid4-hex shape ``cleanup_staged`` checks for, nor
    #     the long-TTL path in ``cleanup_orphans``. The short-TTL branch
    #     in ``cleanup_orphans`` reaps it if it outlives the expected
    #     transient window.
    #   * After rename — ``<uuid>/`` exists AND already contains its
    #     ``.lock`` marker. There is no window in which ``<uuid>/`` is
    #     observable without the marker.
    #
    # Cleanup semantics on failure:
    #   * Partial ``.inprogress_<uuid>/`` is best-effort removed; whatever
    #     survives is reaped by the short-TTL branch of cleanup_orphans.
    # ─────────────────────────────────────────────────────────────────────
    unc_inprogress = Path(unc) / f".inprogress_{sub}"
    marker_inprogress = unc_inprogress / f"{sub}.lock"

    # hardening Phase 5A.2 — timing buckets for observability. Populated
    # inside the closure; read by the log emission below. ``_t_rename`` is
    # None if the rename never happened (mkdir / marker write failed).
    #
    # UPLD-02 follow-up (2026-04-22) — observability extension. The
    # original three sub-timings answered "which phase was slow?" but
    # not "did we hit the timeout?" or "how many SMB retries ate into
    # the budget?". Adding ``retries`` and ``timeout_hit`` lets support
    # correlate a user-reported failure with the exact path through
    # the stage pipeline, without needing to rebuild the app to add
    # diagnostic logging after the fact.
    import time as _time
    import threading as _threading
    _timings: dict[str, float | int | bool | None] = {
        'mkdir_ms': None, 'marker_ms': None, 'rename_ms': None,
        'retries': 0,        # incremented by _smb_op_with_retry on non-first-attempt success
        'timeout_hit': False,  # flipped in the except branch if UNCOperationTimeout fired
    }

    # F-09 fix (2026-04-19) — distinguish "rename never happened" from
    # "rename succeeded but _run_with_timeout's wall-clock fired before
    # the result was delivered" (GIL pressure / SMB latency). The pre-fix
    # cleanup unconditionally deleted ``unc_dir`` on ANY exception, which
    # destroyed already-promoted directories under load. The flag is set
    # IMMEDIATELY after the rename returns; the except handler below
    # checks it before deciding whether to wipe the final paths.
    _promotion_done = _threading.Event()

    def _create_marked_and_promote() -> None:
        # Step 1 — mkdir under quarantine prefix. exist_ok=False asserts
        # that no stale ``.inprogress_<uuid>`` exists (uuid4 collision is
        # cryptographically negligible; exist_ok=False turns a residual
        # from a prior crash into a visible error instead of a silent
        # merge). Not retry-wrapped — see note on ``_smb_op_with_retry``
        # about mkdir retry being a semantic landmine.
        _t0 = _time.monotonic()
        unc_inprogress.mkdir(parents=True, exist_ok=False)
        _t1 = _time.monotonic()
        # Step 2 — marker FIRST, inside the quarantined directory.
        # UPLD-02 Step 3 (2026-04-22): wrapped in SMB transient retry so a
        # brief AV-scanner oplock on the freshly-created directory does
        # not turn one stray ERROR_SHARING_VIOLATION into a whole-stage
        # failure. Retry budget ≪ outer timeout, so retries never starve
        # the operation. ``metrics=_timings`` threads retry counts into
        # the observability log line below.
        _smb_op_with_retry(
            lambda: marker_inprogress.write_text("locked", encoding="ascii"),
            label="marker-write",
            metrics=_timings,
            auth_path=Path(unc),
        )
        _t2 = _time.monotonic()
        # Step 3 — atomic rename. On same volume this is atomic on both
        # Windows (MoveFileEx) and POSIX. The SMB share is a single volume
        # end-to-end. Any observer that sees unc_dir after this call ALSO
        # sees the marker inside it, by construction.
        # UPLD-02 Step 3: same SMB transient retry as Step 2. Covers the
        # ERROR_SHARING_VIOLATION that an AV scan of the new directory
        # can briefly raise on the source of the rename.
        _smb_op_with_retry(
            lambda: os.rename(str(unc_inprogress), str(unc_dir)),
            label="rename-promote",
            metrics=_timings,
            auth_path=Path(unc),
        )
        # F-09: latch promotion-done IMMEDIATELY after the rename returns,
        # before any further work that could raise. ``Event.set()`` is
        # GIL-atomic; no race with the except handler below reading via
        # ``is_set()``.
        _promotion_done.set()
        _t3 = _time.monotonic()
        _timings['mkdir_ms'] = (_t1 - _t0) * 1000.0
        _timings['marker_ms'] = (_t2 - _t1) * 1000.0
        _timings['rename_ms'] = (_t3 - _t2) * 1000.0
    try:
        # UPLD-01 FIX (2026-04-22): timeout is now read from app_config
        # so an operator can tune per-deployment without a code release.
        # Default stays at 10.0 so existing deployments keep the historic
        # behaviour; raising ``staging_promote_timeout_seconds`` in
        # app_config.json is all that is needed on a slow / VPN / AV-
        # scanned LAN where the rename phase legitimately exceeds 10s.
        _run_with_timeout(
            _create_marked_and_promote,
            timeout=_get_stage_promote_timeout(),
            label="stage-atomic-promote",
        )
    except Exception as _outer_exc:
        # ─────────────────────────────────────────────────────────────────
        # UPLD-02 FIX Step 1 (2026-04-22 — follow-up to UPLD-01)
        # ─────────────────────────────────────────────────────────────────
        # The F-09 flag check is a POINT-IN-TIME read. ``_run_with_timeout``
        # intentionally does NOT kill the worker thread (docstring line 66:
        # "The worker is NOT forcibly killed — Python cannot stop a thread
        # blocked in a C-level syscall"). So after we arrive here, the
        # orphan closure may STILL be somewhere between `mkdir` and
        # `_promotion_done.set()`. If it is inside the rename syscall RIGHT
        # NOW and completes a few ms after we read ``is_set()``, the
        # pre-fix flow would:
        #   1. see flag == False,
        #   2. rmdir an empty ``unc_dir`` (no-op — rename hasn't completed
        #      yet on our side, nothing there),
        #   3. raise,
        #   4. THEN the orphan thread completes rename → creates
        #      ``<uuid>/<uuid>.lock`` on disk with no file inside.
        #
        # Result: a ghost directory the caller thinks never existed, which
        # only ``cleanup_orphans`` (1 h TTL, or next server restart) will
        # reap. Multiple timeouts accumulate multiple ghosts. This is the
        # exact orphan-accumulation scenario the reviewer flagged.
        #
        # Two-stage close:
        #   (a) Grace wait up to ``_PROMOTION_GRACE_SECONDS`` so the orphan
        #       has time to flip the flag if it was about to finish the
        #       rename. Most real races resolve within a few dozen ms —
        #       this is the RTT between MoveFileEx returning on the wire
        #       and ``Event.set()`` being observed by this thread.
        #   (b) Decide authoritatively from DISK STATE, not the flag.
        #       ``_promotion_done.is_set() OR unc_dir.exists()`` covers the
        #       case where the orphan thread's rename returned but its
        #       ``set()`` has not yet executed (GIL contention, thread
        #       scheduling). Reading the disk is the only source of truth.
        #
        # If after (a)+(b) we still have no evidence of promotion, we
        # register the UUID as a pending orphan (step 2 below) so a future
        # ``stage_for_upload`` call drains it. The 1 h server sweeper is
        # the ultimate safety net; our opportunistic drain is just faster.
        # ─────────────────────────────────────────────────────────────────
        if isinstance(_outer_exc, UNCOperationTimeout):
            # Observability — record that THIS call hit the wall-clock
            # timeout path, so the log line below tells support whether
            # they are looking at a slow-SMB incident (timeout_hit=True)
            # or a fast-raised-OSError incident (timeout_hit=False).
            _timings['timeout_hit'] = True
            # Orphan thread may still be mid-syscall. Give it a brief
            # grace to set _promotion_done if the rename was about to
            # complete. Event.wait returns immediately if already set.
            _promotion_done.wait(timeout=_PROMOTION_GRACE_SECONDS)

        # Always sweep the quarantine path. If the rename completed it is
        # already gone (rename moved it to unc_dir); unlink/rmdir become
        # FileNotFoundError no-ops swallowed by the try/except.
        try:
            marker_inprogress.unlink(missing_ok=True)
        except Exception:
            pass
        try:
            unc_inprogress.rmdir()
        except Exception:
            pass

        # Authoritative promotion check — flag OR disk state. If EITHER
        # says the directory has been promoted, we treat it as a success
        # and fall through to the copy phase. Otherwise we clean what we
        # can reach now and register the UUID for drain-on-next-entry.
        #
        # F-010 (audit fix): use the bounded probe instead of the raw
        # _path_exists. The raw call enters the SMB redirector against
        # the same unreachable share that just timed out the outer
        # operation; without the bound, this single line could block
        # the calling thread for 30-60 s (Windows OS-level SMB timeout)
        # on top of the budget already exhausted. The bounded variant
        # caps that wait at _RECOVERY_PROBE_TIMEOUT_SECONDS (1 s by
        # default) and treats a hard timeout as "not promoted" — the
        # same outcome the outer logic would have produced if the
        # OS-level wait had eventually returned False.
        _promoted = _promotion_done.is_set() or _path_exists_bounded(
            unc_dir, auth_path=Path(unc), label="promote-check-unc_dir",
        )

        # ─────────────────────────────────────────────────────────────────
        # UPLD-02 follow-up (2026-04-22) — reject partial promotion.
        # ─────────────────────────────────────────────────────────────────
        # Reviewer finding: the `exists()` check is necessary but NOT
        # sufficient. On same-volume same-share MoveFileEx the rename is
        # atomic so if ``unc_dir`` exists, its ``.lock`` marker MUST also
        # exist (it was inside ``unc_inprogress`` before the rename). But
        # SMB network partitions can leave weird partial states where
        # ``unc_dir`` appears empty — there is no OS guarantee across a
        # network outage mid-syscall.
        #
        # Falling through to the copy phase on a marker-less ``unc_dir``
        # is unsafe: ``cleanup_orphans`` Category 3 (lines 860-864 below)
        # reaps unmarked directories at ``max_age_seconds`` (1 h default)
        # EVEN IF the user's file is inside them. We would be racing the
        # server sweeper for however long the user's import takes.
        #
        # So: if we see partial promotion, treat it as failure. Wipe the
        # half-state so the same UUID cannot be reused, register for
        # drain-on-next-entry to catch any straggling orphan completion,
        # and raise.
        if _promoted and not _path_exists_bounded(
            marker_unc, auth_path=Path(unc), label="promote-check-marker",
        ):  # F-010: bounded — see promote-check-unc_dir comment above
            logger.error(
                "stage_for_upload: partial promotion detected (unc_dir=%s "
                "exists but marker=%s missing). Wiping half-state to avoid "
                "cleanup_orphans Category-3 reaping while the user is "
                "still populating the directory.",
                unc_dir, marker_unc,
            )
            try:
                shutil.rmtree(unc_dir, ignore_errors=True)
            except Exception:
                pass
            _register_pending_orphan(sub, unc)
            raise  # the original UNCOperationTimeout or OSError

        if _promoted:
            # F-010: even the diagnostic warning's path probes go
            # through the bounded helper. Two unbounded stat() calls
            # back-to-back would re-enter the SMB redirector and add
            # another OS-level wait per probe just to render a log line.
            logger.warning(
                "stage_for_upload: timeout/exception fired but promotion "
                "is on disk (unc_dir=%s flag=%s disk=%s marker=%s). "
                "Treating as success — investigate recurrence (SMB "
                "latency, GIL contention, AV scan).",
                unc_dir,
                _promotion_done.is_set(),
                _path_exists_bounded(
                    unc_dir, auth_path=Path(unc),
                    label="promote-log-unc_dir",
                ),
                _path_exists_bounded(
                    marker_unc, auth_path=Path(unc),
                    label="promote-log-marker",
                ),
            )
            # Fall through to the rest of stage_for_upload (target copy).
        else:
            # Register UUID for drain-on-next-entry BEFORE raising so the
            # registration is not lost if the caller dies immediately
            # after. The orphan closure may still produce a ghost directory
            # AFTER we raise; the next stage call will rmtree it.
            _register_pending_orphan(sub, unc)
            try:
                marker_unc.unlink(missing_ok=True)
            except Exception:
                pass
            try:
                unc_dir.rmdir()
            except Exception:
                pass
            raise

    # hardening Phase 5A.2 — emit observability for the stage/promote
    # phase. Not a hot path (one log per user-initiated upload), so we
    # always emit at INFO with the three sub-timings. Consumers filter
    # for rename_ms > 100 (slow SMB) or mkdir_ms > 500 (share unhealthy)
    # as described in the monitoring checklist in hardening.md.
    #
    # UPLD-02 follow-up (2026-04-22): extended with ``retries`` and
    # ``timeout_hit`` so support can distinguish:
    #   * Happy path: retries=0 timeout_hit=False
    #   * Transient SMB absorbed by internal retry: retries>0
    #     timeout_hit=False (healthy recovery — don't page)
    #   * Timeout + race resolved via grace wait: retries=0
    #     timeout_hit=True (the stage_for_upload still succeeded, but
    #     the SMB redirector is reporting latencies outside the
    #     configured budget — tune ``staging_promote_timeout_seconds``
    #     or investigate the share)
    #   * Timeout + retries: both non-zero (share is actively degraded)
    _t_mkdir = _timings.get('mkdir_ms')
    _t_marker = _timings.get('marker_ms')
    _t_rename = _timings.get('rename_ms')
    logger.info(
        "stage_promote mkdir_ms=%.1f marker_ms=%.1f rename_ms=%.1f "
        "retries=%d timeout_hit=%s",
        float(_t_mkdir) if _t_mkdir is not None else -1.0,
        float(_t_marker) if _t_marker is not None else -1.0,
        float(_t_rename) if _t_rename is not None else -1.0,
        int(_timings.get('retries', 0) or 0),
        bool(_timings.get('timeout_hit', False)),
    )

    target_unc = unc_dir / safe_name
    target_local = local_dir / safe_name
    # Batch 08 / Snake.md 7.3: confirm the resolved target still lives
    # inside the staging root. Guards against pathlib's absorbent-rhs
    # behaviour if safe_name ever slips through (defence-in-depth).
    try:
        assert_inside(target_unc, Path(unc))
    except Exception as exc:
        try:
            marker_unc.unlink(missing_ok=True)
            unc_dir.rmdir()
        except Exception:
            pass
        raise RuntimeError(
            f'stage_for_upload: target {target_unc} escaped staging root {unc}'
        ) from exc

    try:
        # F-011 (audit fix): pass the lock marker so the copy phase
        # spawns a heartbeat thread that bumps marker.mtime every
        # ~60 s. Without this the marker mtime stayed at staging-start
        # time forever, and any copy whose wall-clock exceeded the
        # cleanup_orphans Category-2 ``max_age_seconds`` (1 h default)
        # was at risk of mid-copy reaping by the server-side sweep.
        _copy_with_progress(
            local_path,
            target_unc,
            progress_callback,
            auth_path=Path(unc),
            marker_path=marker_unc,
        )
    except Exception:
        # Cleanup partial state
        try:
            target_unc.unlink(missing_ok=True)
            marker_unc.unlink(missing_ok=True)
            unc_dir.rmdir()
        except Exception:
            pass
        raise

    return str(target_local)


# F-011 (audit fix): how often to bump the lock-marker mtime during a
# long copy. cleanup_orphans Category-2 reaps marked staging
# directories whose marker mtime is older than max_age_seconds (1h
# default). Refreshing every 60 s leaves a comfortable margin under
# the 1h TTL even if a single heartbeat fails. Tunable via
# app_config (``staging_heartbeat_interval_seconds``); clamped to
# [5, max_age_seconds // 4] at read-time so an operator typo cannot
# brick uploads or starve the cleanup race protection.
_STAGING_HEARTBEAT_INTERVAL_DEFAULT_SECONDS: float = 60.0
_STAGING_HEARTBEAT_INTERVAL_MIN_SECONDS: float = 5.0
_STAGING_HEARTBEAT_INTERVAL_MAX_SECONDS: float = 900.0  # 15 min hard ceiling
# Per-tick budget for the os.utime call wrapped in _run_with_timeout.
# Short because os.utime on a healthy SMB is microseconds; a hung
# share should not stall the heartbeat thread + accumulate work.
_STAGING_HEARTBEAT_TOUCH_TIMEOUT_SECONDS: float = 1.0


def _get_staging_heartbeat_interval() -> float:
    """Read the heartbeat cadence from app_config with safe clamping.

    F-011 (audit fix): a misconfigured value cannot disable the
    heartbeat (which would silently re-introduce the race) nor make
    it so frequent that healthy uploads pay meaningful overhead.
    """
    try:
        from utils import app_config
        raw = app_config.get(
            "staging_heartbeat_interval_seconds",
            _STAGING_HEARTBEAT_INTERVAL_DEFAULT_SECONDS,
        )
        value = float(raw)
    except Exception as exc:
        logger.warning(
            "upload_staging: could not read "
            "staging_heartbeat_interval_seconds (%s) — using default %.1fs",
            exc, _STAGING_HEARTBEAT_INTERVAL_DEFAULT_SECONDS,
        )
        return _STAGING_HEARTBEAT_INTERVAL_DEFAULT_SECONDS
    if value < _STAGING_HEARTBEAT_INTERVAL_MIN_SECONDS:
        return _STAGING_HEARTBEAT_INTERVAL_MIN_SECONDS
    if value > _STAGING_HEARTBEAT_INTERVAL_MAX_SECONDS:
        return _STAGING_HEARTBEAT_INTERVAL_MAX_SECONDS
    return value


def _start_marker_heartbeat(
    marker_path: Path,
    *,
    interval_seconds: float | None = None,
    auth_path: str | Path | None = None,
) -> tuple[threading.Event, threading.Thread] | None:
    """Spawn a daemon thread that bumps ``marker_path`` mtime every
    ``interval_seconds`` until the returned Event is set.

    Returns ``(stop_event, thread)`` on success, or ``None`` when the
    marker path is falsy (caller is on a path that never created a
    marker — the heartbeat is unnecessary). The caller MUST set the
    event AND join the thread when the copy finishes (success or
    failure) so the daemon does not outlive the staging operation.

    F-011 (audit fix): the heartbeat MUST NOT abort the copy on
    failure. Bumping the marker mtime is a cleanup-race mitigation,
    NOT a copy-correctness invariant. A transient os.utime failure
    is logged at WARNING and retried on the next tick; the copy is
    free to continue. Worst case: a long enough heartbeat outage
    aligns with a cleanup_orphans run AND the original race fires —
    that is exactly the pre-fix behaviour, no worse than before.
    """
    if marker_path is None:
        return None
    if interval_seconds is None:
        interval_seconds = _get_staging_heartbeat_interval()

    stop_event = threading.Event()

    def _heartbeat() -> None:
        consecutive_failures = 0
        while not stop_event.wait(interval_seconds):
            try:
                _run_with_timeout(
                    lambda: os.utime(str(marker_path), None),
                    timeout=_STAGING_HEARTBEAT_TOUCH_TIMEOUT_SECONDS,
                    label="marker-heartbeat",
                )
                consecutive_failures = 0
            except Exception as exc:
                # Documented invariant: never abort the copy. Just log
                # and retry. Sparse logging — first failure immediately,
                # then every 10th to avoid flooding under sustained
                # share-degraded conditions.
                consecutive_failures += 1
                if consecutive_failures == 1 or consecutive_failures % 10 == 0:
                    logger.warning(
                        "upload_staging: marker heartbeat for %s failed "
                        "(consecutive=%d): %s",
                        marker_path, consecutive_failures, exc,
                    )

    thread = threading.Thread(
        target=_heartbeat,
        name=f"stage-marker-heartbeat-{marker_path.name}",
        daemon=True,
    )
    thread.start()
    return stop_event, thread


def _copy_with_progress(
    src: Path,
    dst: Path,
    progress_callback: Callable[[int, int], None] | None,
    *,
    auth_path: str | Path | None = None,
    marker_path: Path | None = None,
    heartbeat_interval_seconds: float | None = None,
) -> None:
    """R8-13: progress feedback for files >5MB; plain copy below threshold.

    Atomic semantics (C3 hardening): the copy writes to ``dst + ".part"``
    first and only renames onto ``dst`` after the last byte lands and
    ``fsync`` returns. Without this, an SMB disconnect halfway through a
    300 MB Excel upload would leave a corrupted file sitting at the
    final name — the orphan sweeper can't tell it apart from a
    finished file (the lock marker ages out after an hour), and the
    server-side import later reads garbage. ``os.replace`` is atomic on
    the same filesystem, so a partial ``.part`` is either promoted in
    full or never seen.

    F-011 (audit fix) — lock-marker heartbeat for long copies.

    Pre-fix the lock marker (``<unc_dir>/<sub>.lock``) was written ONCE
    by ``_create_marked_and_promote`` at staging start and never touched
    again. ``cleanup_orphans`` Category 2 reaps marked staging directories
    whose marker mtime is older than ``max_age_seconds`` (1 h default).
    Any copy whose wall-clock exceeds 1 h was therefore racing the
    server-side sweep — the sweeper would ``shutil.rmtree`` the
    in-progress ``.part`` file mid-write and the user's import died
    with an opaque ``FileNotFoundError``.

    Post-fix, when the caller passes ``marker_path`` we spawn a daemon
    heartbeat thread that bumps the marker mtime every
    ``staging_heartbeat_interval_seconds`` (60 s default, clamped
    [5, 900]). cleanup_orphans Category 2 then keys on "was the
    marker touched recently" — which directly encodes "upload is
    alive" — and a copy that exceeds 1 h is no longer at risk.

    The heartbeat is a CLEANUP-RACE MITIGATION, NOT a copy-correctness
    invariant. If ``os.utime`` raises (e.g. transient SMB hiccup) the
    heartbeat thread logs at WARNING and retries on the next tick; the
    copy is free to proceed. The worst case is identical to the
    pre-fix behaviour — copy exceeds max_age, sweeper races. Documented
    as KNOWN LIMITATION inside ``_start_marker_heartbeat``.

    ⚠️ INVARIANT: any future bypass of this helper (alternative
    streaming uploader, direct shutil.copy from a script) MUST also
    implement the heartbeat or it inherits the F-011 race.

    Args:
        src: source local file.
        dst: destination on the SMB share.
        progress_callback: optional R8-13 progress reporter.
        auth_path: hint for UNCAuthenticationError wrapping.
        marker_path: F-011 — path to the lock marker file. When None,
            the heartbeat is not started (the caller is on a non-
            staging path that has no marker to refresh).
        heartbeat_interval_seconds: optional override of the cadence
            for tests / future tuning. None → read from app_config
            via _get_staging_heartbeat_interval.
    """
    total = src.stat().st_size
    THRESHOLD = 5 * 1024 * 1024
    # Stage at ``dst + ".part"`` so an unclean exit cannot leave a
    # half-written file at the final name. The lock marker already
    # covers the containing directory, so the ``.part`` suffix is
    # extra information for human debugging more than a safety layer.
    tmp = dst.with_name(dst.name + ".part")
    # F-011: spawn the marker heartbeat BEFORE the copy starts so the
    # cleanup-race window is closed for the entire copy duration. The
    # returned (stop_event, thread) pair MUST be cleaned up in the
    # finally block below regardless of copy outcome.
    _heartbeat = _start_marker_heartbeat(
        marker_path,
        interval_seconds=heartbeat_interval_seconds,
        auth_path=auth_path,
    )
    try:
        if progress_callback is None or total < THRESHOLD:
            shutil.copy2(src, tmp)
        else:
            chunk = 1024 * 1024
            copied = 0
            with open(src, "rb") as fin, open(tmp, "wb") as fout:
                while True:
                    buf = fin.read(chunk)
                    if not buf:
                        break
                    fout.write(buf)
                    copied += len(buf)
                    try:
                        progress_callback(copied, total)
                    except Exception:
                        pass
                # Force the bytes out to disk before the rename. Without
                # the flush+fsync a power loss between ``close`` and
                # ``rename`` can leave an empty but existing final file
                # on some filesystems. fsync on SMB shares is a no-op
                # on older Windows stacks but harmless.
                fout.flush()
                try:
                    os.fsync(fout.fileno())
                except OSError:
                    pass
            # F-005: preserve timestamps + permissions the raw write
            # path drops. ``copystat`` must run BEFORE the rename so
            # the destination's own mtime/ctime reflect the copy event.
            shutil.copystat(src, tmp)
        # Atomic promotion — ``os.replace`` is atomic on the same
        # volume (true for our case: ``tmp`` and ``dst`` share the
        # same staging-uuid directory on the same SMB share).
        os.replace(tmp, dst)
    except Exception as exc:
        # On any failure — IO error, progress_callback raising, SMB
        # drop — clean up the partial file so the next retry starts
        # fresh and the orphan sweeper doesn't face stale ``.part``
        # files in an otherwise-valid staging directory.
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        if _is_unc_auth_error(exc):
            raise _wrap_unc_auth_error(auth_path or dst.parent, exc) from exc
        raise
    finally:
        # F-011: stop + join the heartbeat regardless of copy outcome.
        # The thread is daemon so it won't block process shutdown, but
        # leaving it alive past _copy_with_progress would race the
        # surrounding cleanup which may unlink the marker file.
        if _heartbeat is not None:
            _stop_event, _hb_thread = _heartbeat
            _stop_event.set()
            try:
                # 2x heartbeat interval is plenty — the wait inside the
                # thread is interruptible via stop_event.wait so the
                # join returns immediately on a healthy tick.
                _hb_thread.join(
                    timeout=max(
                        2.0 * _STAGING_HEARTBEAT_TOUCH_TIMEOUT_SECONDS,
                        2.0,
                    ),
                )
            except Exception as _join_exc:
                logger.debug(
                    "_copy_with_progress: heartbeat join raised: %s",
                    _join_exc,
                )


_UUID_HEX_PATTERN = __import__('re').compile(r'^[0-9a-fA-F]{32}$')


def _cleanup_staged_body(server_local_path: str) -> None:
    """Synchronous body of ``cleanup_staged`` — does the actual UNC
    touches. Pulled into its own helper so ``cleanup_staged`` can
    dispatch it through ``_run_with_timeout`` without repeating the
    structural guards.

    Batch 08 / Snake.md 7.4: defence against a caller that passes an
    empty or truncated path. The legacy code derived
    ``unc_dir = unc_path.parent`` and then globbed ``*.lock`` +
    ``rmdir()`` — with ``server_local_path = '<staging_root>'`` the
    parent IS the staging root and the glob would sweep every active
    upload's lock. We now refuse to operate unless:
        * the resolved ``unc_dir`` is a DIRECT child of the staging
          root (one level down, not the root itself), and
        * the directory name matches uuid4-hex (32 hex chars), which
          is the shape produced by ``stage_for_upload``.
    Anything else = bug or attack. Log + return without touching the
    filesystem.
    """
    cfg = _get_config()
    if cfg is None:
        return
    _unc_root, _ = cfg
    unc_path = Path(_to_unc_path(server_local_path))
    unc_dir = unc_path.parent
    # Batch 08 / Snake.md 7.4: structural guards.
    try:
        unc_dir_resolved = unc_dir.resolve()
        root_resolved = Path(_unc_root).resolve()
    except Exception:
        logger.warning(
            'cleanup_staged: cannot resolve %s — refusing', unc_dir,
        )
        return
    if unc_dir_resolved == root_resolved:
        logger.error(
            'cleanup_staged: refusing to operate on staging root %s '
            '(server_local_path=%r)', root_resolved, server_local_path,
        )
        return
    if unc_dir_resolved.parent != root_resolved:
        logger.error(
            'cleanup_staged: unc_dir %s is not a direct child of '
            'staging root %s — refusing', unc_dir_resolved, root_resolved,
        )
        return
    if not _UUID_HEX_PATTERN.match(unc_dir_resolved.name):
        logger.error(
            'cleanup_staged: unc_dir name %r is not a uuid4-hex '
            'pattern — refusing', unc_dir_resolved.name,
        )
        return

    if unc_path.exists():
        unc_path.unlink()
    # Remove lock marker
    for marker in unc_dir.glob("*.lock"):
        try:
            marker.unlink()
        except Exception:
            pass
    # Remove the now-empty directory
    try:
        unc_dir.rmdir()
    except OSError:
        pass


# F-013 (2026-04-24): the default wall-clock budget for one
# ``cleanup_staged`` call. Generous enough to absorb a slow-but-
# functional SMB share (typical healthy cleanup finishes in <100 ms;
# 5 s covers a congested Wi-Fi link), short enough that neither the
# RPC client's finally block nor an operator-triggered cleanup ever
# sits on a hung SMB redirector for the Windows 30-60 s OS default.
_CLEANUP_STAGED_TIMEOUT_DEFAULT_SECONDS: float = 5.0


def cleanup_staged(
    server_local_path: str,
    *,
    timeout: float = _CLEANUP_STAGED_TIMEOUT_DEFAULT_SECONDS,
) -> None:
    """Remove a staged file (and its directory + lock marker).

    F-013 (2026-04-24): the UNC operations now run under
    ``_run_with_timeout`` so a degraded / unreachable SMB share
    cannot block the caller for tens of seconds. Cleanup stays
    best-effort — the function catches the resulting
    ``UNCOperationTimeout`` (and any other exception) and logs a
    warning; the server-side ``cleanup_orphans`` sweep (1 h TTL)
    reaps the orphan directory whether or not this call succeeded.

    Args:
        server_local_path: Path under ``staging_local`` to remove.
        timeout: Wall-clock budget in seconds for the UNC round-trip.
            Callers on the Qt GUI thread should prefer
            :func:`cleanup_staged_async` so the main thread never
            waits at all.
    """
    if not _is_client_mode():
        return
    if not server_local_path:
        return
    try:
        _run_with_timeout(
            lambda: _cleanup_staged_body(server_local_path),
            timeout=timeout,
            label='cleanup-staged',
        )
    except UNCOperationTimeout as exc:
        logger.warning(
            'cleanup_staged: timed out after %.1fs cleaning %r — '
            'leaving the staged directory for the server-side orphan '
            'sweep. %s', timeout, server_local_path, exc,
        )
    except Exception as exc:
        logger.warning(
            'cleanup_staged failed for %s: %s', server_local_path, exc,
        )


# F-013 (2026-04-24): a daemon thread pool for fire-and-forget
# cleanup calls from GUI code paths. Created lazily on first use so
# tests that never touch staging don't spawn an idle pool. A single
# worker is enough: cleanups are infrequent (one per import or one
# per file-bearing save) and each is already bounded by
# ``_CLEANUP_STAGED_TIMEOUT_DEFAULT_SECONDS``.
_async_cleanup_pool: concurrent.futures.ThreadPoolExecutor | None = None
_async_cleanup_pool_lock = threading.Lock()


def _get_async_cleanup_pool() -> concurrent.futures.ThreadPoolExecutor:
    global _async_cleanup_pool
    with _async_cleanup_pool_lock:
        if _async_cleanup_pool is None:
            _async_cleanup_pool = concurrent.futures.ThreadPoolExecutor(
                max_workers=2,
                thread_name_prefix='cleanup-staged-async',
            )
        return _async_cleanup_pool


def cleanup_staged_async(
    server_local_path: str,
    *,
    timeout: float = _CLEANUP_STAGED_TIMEOUT_DEFAULT_SECONDS,
) -> None:
    """F-013 (2026-04-24): fire-and-forget variant of
    :func:`cleanup_staged` for GUI callers.

    Submits the cleanup to a daemon thread pool and returns
    immediately, so the Qt main thread never waits — not even for
    the short ``timeout`` budget the synchronous entry point carries.
    Any failure (timeout or otherwise) is logged by the synchronous
    body; the server's ``cleanup_orphans`` sweep is the ultimate
    backstop.

    Use this from GUI surfaces such as
    ``import_window._cleanup_staged_file`` (``closeEvent``, file-
    picker retry). Background / worker threads can continue calling
    :func:`cleanup_staged` directly since a bounded block there is
    acceptable.
    """
    if not _is_client_mode():
        return
    if not server_local_path:
        return
    try:
        _get_async_cleanup_pool().submit(
            cleanup_staged, server_local_path, timeout=timeout,
        )
    except Exception as exc:
        # A submit() failure (e.g. interpreter shutdown) is already an
        # edge case; falling back to the synchronous path is worse
        # than logging and moving on.
        logger.warning(
            'cleanup_staged_async: could not dispatch cleanup for '
            '%s: %s', server_local_path, exc,
        )


_INPROGRESS_PREFIX = ".inprogress_"

# hardening Phase 4 (2026-04-18) — a quarantine directory that survived
# past this window is a crash-orphan from SIGKILL-between-mkdir-and-rename
# and must be reaped. The window is deliberately short (60 s): a healthy
# rename completes in milliseconds on any same-volume filesystem, including
# a saturated SMB share. 60 s is two orders of magnitude above the worst
# measured healthy case — short enough that operators are not surprised by
# a minutes-long rubble trail, long enough not to race a legitimate slow
# upload start.
_INPROGRESS_ORPHAN_TTL_SECONDS = 60


def cleanup_orphans(max_age_seconds: int = 3600) -> int:
    """Server-side startup sweep (R2-14).

    Deletes staging subdirs in three categories:

      1. ``.inprogress_<uuid>`` quarantine dirs (hardening Phase 4) —
         reaped with a short TTL (``_INPROGRESS_ORPHAN_TTL_SECONDS``,
         default 60 s). A healthy ``stage_for_upload`` promotes these
         via ``os.rename`` within milliseconds; anything that survives
         past a minute is crash-debris from a process that died BETWEEN
         mkdir and rename.

      2. Final ``<uuid>/`` directories whose ``.lock`` marker is OLDER
         than ``max_age_seconds`` — the original R2-14 contract.

      3. Unmarked ``<uuid>/`` directories whose own mtime is older than
         ``max_age_seconds`` — analysis/002 defence-in-depth for any
         caller that bypasses the atomic primitive above. The atomic
         rename in Phase 4 makes this case nearly impossible for clean
         callers, but the fallback is still cheap and still correct.

    Returns the number of directories removed.
    """
    cfg = _get_config()
    if cfg is None:
        return 0
    _unc, local = cfg
    root = Path(local)
    if not root.exists():
        return 0
    import time
    now = time.time()
    removed = 0
    for sub in root.iterdir():
        if not sub.is_dir():
            continue

        # Category 1 — hardening Phase 4 quarantine dirs.
        if sub.name.startswith(_INPROGRESS_PREFIX):
            try:
                age = now - sub.stat().st_mtime
            except OSError:
                continue
            if age < _INPROGRESS_ORPHAN_TTL_SECONDS:
                # Young quarantine dir — a rename is likely in flight,
                # leave it alone. Same-volume ``os.rename`` completes
                # in milliseconds, so anything younger than the TTL is
                # almost certainly not an orphan.
                continue
            try:
                shutil.rmtree(sub)
                removed += 1
                logger.info(
                    'cleanup_orphans: reaped quarantine dir %s '
                    '(age %.1fs > %ds TTL) — crash-orphan from '
                    'SIGKILL-between-mkdir-and-rename.',
                    sub.name, age, _INPROGRESS_ORPHAN_TTL_SECONDS,
                )
            except Exception as exc:
                logger.warning(
                    'cleanup_orphans: failed to remove quarantine '
                    'dir %s: %s', sub, exc,
                )
            continue

        markers = list(sub.glob("*.lock"))
        if markers:
            try:
                if (now - markers[0].stat().st_mtime) < max_age_seconds:
                    continue
            except OSError:
                continue
        else:
            # Category 3 — analysis/002 defence-in-depth: an unmarked
            # directory could be a half-created upload that has not yet
            # written its ``.lock`` marker, OR a true crash-orphan. The
            # atomic rename in Phase 4 makes this case near-impossible
            # for well-behaved callers, but we keep the fallback.
            try:
                if (now - sub.stat().st_mtime) < max_age_seconds:
                    continue
            except OSError:
                continue
        try:
            shutil.rmtree(sub)
            removed += 1
        except Exception:
            pass
    return removed
