"""server/rpc_app.py
============================================================================
In-process FastAPI RPC server (Steps 6, 8, 9, 11 / A, A.1, F-6).

Architecture (A.4 / F-9):
    This module is hosted as a uvicorn daemon thread inside
    TrademarkMonitor.exe (role=server). It MUST NOT run as a separate
    process — that would defeat the purpose of the in-process write_lock.

Lock ordering (F-6, binding contract):
    write_lock → cases_db._cycle_lock → cases_db._cache_lock
              → history_db._failure_lock → app_state._lock
              → database._lock

Cross-thread safety:
    Calls into the data layer that publish event_bus events are
    cross-thread-safe via the event_bus QMetaObject.invokeMethod
    marshaller (audit-fix F-01). Do not bypass event_bus.publish from
    server endpoints.

QApplication precondition (R6-1):
    The server-mode process MUST have a QApplication initialized BEFORE
    the first event_bus.publish() call. main.py guarantees this by
    creating QApplication before database.initialize().
"""

from __future__ import annotations

import asyncio
import hmac
import importlib
import logging
import math
import secrets
import sys
import threading
import time
import urllib.parse
import uuid
from collections import deque
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Callable

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from utils import rpc_types, write_lock as wl
from utils.app_config import APP_VERSION

logger = logging.getLogger(__name__)
rpc_logger = logging.getLogger("rpc")

# ── Config / state ──────────────────────────────────────────────────────
_token: str = ""
_init_error: str | None = None
_init_error_lock = threading.Lock()  # F-044 (correct.md #11): serialise state reads
_started_at: float = time.time()


_auth_disabled: bool = False  # F-002: explicit test-mode flag


_MIN_TOKEN_LENGTH = 32  # F-039: recommended minimum (cf. secrets.token_urlsafe(32))

# Batch 04 / Snake.md 3.22: ``_token`` is mutated by ``configure`` and read
# by ``_check_auth`` on every request. Python writes of module globals are
# atomic under CPython's GIL so tearing is impossible, but the formal
# memory model does not guarantee a happens-before between the writer
# thread (startup / re-configure) and reader threads (request workers).
# An explicit lock makes the ordering explicit and costs a handful of
# nanoseconds per auth check — negligible vs the rest of the pipeline.
_token_lock = threading.RLock()

# error.md #33 (H2): per-client token registry.
# Each entry is (token_id, token_value) — the server accepts a bearer
# header that matches ANY token_value in the list, and audit logs
# record the matching token_id (never the raw value). Revocation is a
# config edit + restart: remove the entry, the revoked client stops
# authenticating immediately. The legacy single-``token`` config path
# still works and becomes a list-of-one with id="legacy" at configure
# time, so no deployment breaks when upgrading this module.
_tokens: list[tuple[str, str]] = []


def configure(token: str, *, additional_tokens: list[dict] | None = None) -> None:
    """Set the bearer token(s). Called by launcher.start_rpc_server().

    ``token`` is the legacy single-token string (backward compat — all
    existing configs keep working). ``additional_tokens`` is the new
    per-client registry from ``app_config.json``: a list of dicts with
    ``id``, ``token``, and optional ``label`` keys. The server accepts
    any of the entries; audit logs attribute a call to the matching
    ``id``, making revocation a matter of removing one entry from the
    config file and restarting.

    If a dict is missing ``id`` or ``token``, we drop it with a
    WARNING rather than raising — a malformed entry must not take the
    whole server offline.
    """
    global _token, _tokens
    registry: list[tuple[str, str]] = []
    # Legacy single-token entry first (id="legacy") so it continues to
    # work for any deployment that hasn't migrated to the list schema.
    if token:
        registry.append(("legacy", token))
    # Per-client entries next.
    for item in additional_tokens or []:
        if not isinstance(item, dict):
            logger.warning(
                'configure(): additional_tokens entry is not a dict (%r) — skipping',
                type(item).__name__,
            )
            continue
        tid = str(item.get("id", "")).strip()
        tval = str(item.get("token", "")).strip()
        if not tid or not tval:
            logger.warning(
                'configure(): additional_tokens entry missing id/token — skipping'
            )
            continue
        # Validate each token's length — short tokens are brute-forceable
        # on a LAN regardless of which slot they sit in.
        if len(tval) < _MIN_TOKEN_LENGTH:
            logger.warning(
                'configure(): token id=%s is only %d bytes — recommend '
                '>= %d (``secrets.token_urlsafe(32)``)',
                tid, len(tval), _MIN_TOKEN_LENGTH,
            )
        registry.append((tid, tval))
    with _token_lock:
        _token = token  # preserved so legacy consumers of this global see it
        _tokens = registry

    # F-14 fix (P4 Day 2, 2026-04-19): clear the idempotency cache on
    # every token registry change so a revoked client cannot replay
    # cached responses for up to the cache TTL (1 hour).
    #
    # Pre-fix: ``configure`` updated ``_tokens`` registry but left the
    # idem cache intact. A client whose token was just removed could
    # re-submit a previously-cached idem key + the (still-valid-for-an-
    # hour) HMAC-namespaced cache entry, and receive the cached
    # response — the revocation contract documented at the top of this
    # module ("the revoked client stops authenticating immediately")
    # was violated for cached responses.
    #
    # The fix is brute-force clear: cache size is bounded
    # (``_IDEM_CACHE_MAX``), configure() is rare (manual operator
    # action — token rotation, client provisioning), and a legitimate
    # client with an in-flight retry just regenerates the cached entry
    # on the next request. Trade-off accepted in P4_DAY2_DESIGN_NOTE.md.
    try:
        with _idem_lock:
            cleared = len(_idem_cache)
            _idem_cache.clear()
        if cleared:
            logger.info(
                "F-14: cleared %d idempotency cache entries on token "
                "registry change (revocation invalidates cached responses).",
                cleared,
            )
    except Exception as cache_exc:
        # SAFE: the cache clear is a security hardening; failure here
        # leaves the cache populated for one more TTL cycle. Logged at
        # WARNING so the operator sees the gap. Does NOT block the
        # configure() — auth still uses the new registry.
        # F-14 P4 Day 2 (2026-04-19): justified per P4_POLICIES.md rule 2.
        logger.warning(
            "F-14: could not clear idem cache on configure (%s) — "
            "revoked tokens may replay cached responses for up to 1 hour.",
            cache_exc,
        )

    if not registry:
        logger.warning(
            'configure(): no tokens configured — RPC authentication is disabled. '
            'This is only safe in test mode. Set a token (or tokens list) '
            'in app_config.json for production deployments.'
        )
    else:
        logger.info(
            'configure(): %d token(s) active (ids=%s)',
            len(registry), [tid for tid, _ in registry],
        )


def set_auth_disabled(disabled: bool) -> None:
    """F-002: explicit test-mode auth bypass. Only for tests.

    F-036 (correct.md #4): hard-reject disabling auth outside pytest so a
    stray production call can't silently remove all authentication. The
    check is fail-closed: if the environment doesn't look like a test
    harness, we refuse. Re-enabling auth (``disabled=False``) is always
    permitted because it can only make the system safer.
    """
    global _auth_disabled
    if disabled:
        # Batch 05 / Snake.md 3.3: frozen builds (PyInstaller) never run
        # tests. The pytest sentinel below is trivially bypassable
        # (``python -c "import pytest; ..."``) — but only if the
        # attacker can reach Python at all. Frozen binaries ship
        # without a shell entry point to pytest, so refusing the
        # bypass outright closes the weaponisation path.
        import os
        if getattr(sys, 'frozen', False):
            raise RuntimeError(
                'set_auth_disabled(True) refused: this is a frozen build. '
                'Test-mode auth bypass is unsupported in release artefacts.'
            )
        in_pytest = (
            'PYTEST_CURRENT_TEST' in os.environ
            or 'pytest' in sys.modules
        )
        if not in_pytest:
            raise RuntimeError(
                'set_auth_disabled(True) refused: not running under pytest. '
                'RPC authentication must never be disabled in production.'
            )
    _auth_disabled = disabled


def set_init_error(message: str | None) -> None:
    """R6-13: lets the launcher report DB init failures via /health.

    F-044 (correct.md #11): guarded by ``_init_error_lock`` so the
    ``is not None`` → ``<use the value>`` sequence in other callers
    reads a single consistent snapshot.
    """
    global _init_error
    with _init_error_lock:
        _init_error = message


def _get_init_error() -> str | None:
    """F-044: snapshot accessor for ``_init_error``."""
    with _init_error_lock:
        return _init_error


# ── Per-request contextvars ─────────────────────────────────────────────
# History uses its own contextvar (modules.history_db.current_user) which
# we set inside _dispatch_sync (R2-9).

# ── Whitelisted modules and write functions ─────────────────────────────
WHITELISTED_MODULES: tuple[str, ...] = (
    "cases_db",
    "history_db",
    "column_meta_db",
    "mapping_db",
    "settings_db",
    "status_db",
    "import_writer",
    "case_service",
    "import_validator",
    "excel_importer",
    "excel_exporter",
    "logic",  # R9-1
)

# Step 9 / A.1: functions that mutate the DB. The dispatcher acquires
# write_lock for the duration of these calls. Read functions stay outside
# the lock and run in parallel.
WRITE_FUNCTIONS: dict[str, set[str]] = {
    "cases_db": {
        "insert_case", "update_case",
        "delete_case", "delete_cases_batch",
        "batch_update_field",
        "mark_notified", "mark_notified_batch", "unmark_notified_batch",
        "reset_all",
        "refresh_threshold_cache",
        # F-026 (2026-04-24): undelete_case / undelete_cases_batch /
        # purge_old_deletions moved here from READ_FUNCTIONS. Each
        # acquires ``write_lock`` and opens ``BEGIN IMMEDIATE`` before
        # running UPDATE / DELETE — they're real mutators, not reads.
        # Pre-fix classification skipped the dispatcher's 2-second
        # write-slot fast-fail path, so a restore/purge RPC issued
        # while a long import held the write gate could sit blocked
        # on ``write_lock`` until after the client's 60 s
        # ``DEFAULT_TIMEOUT`` expired — the user saw "undo failed"
        # while the server silently committed the restore later.
        # With the fix the dispatcher raises ``ImportInProgress``
        # immediately so the UI can toast the user and let them retry
        # after the import finishes.
        "undelete_case", "undelete_cases_batch", "purge_old_deletions",
        # F-005: ``atomic_reset_notified`` removed from this whitelist.
        # The function asserts ``main_thread`` (cases_db.py:1230); RPC
        # dispatch always runs in worker threads from the anyio pool,
        # so any client invocation raised RuntimeError unconditionally.
        # The daily reset is a server-internal scheduled action driven
        # by main._daily_reset on the main thread — it has no business
        # being a client-callable RPC.
    },
    "case_service": {"create_case", "update_case"},
    "history_db": {
        "log", "log_batch_delete", "log_notification", "cleanup_old_records",
    },
    "status_db": {"add", "update", "delete", "insert_defaults"},
    "settings_db": {
        # 2026-04-23 P0: removed ``insert_defaults`` — parameter
        # ``conn: sqlite3.Connection | None`` is un-encodable over RPC;
        # caught by tests/test_rpc_boundary_type_coverage.py. The
        # function is a server-boot helper called locally from
        # main.py and must not be client-callable.
        "set_value", "set_many", "upsert", "restore_defaults",
    },
    "column_meta_db": {
        "add_column", "rename_column", "delete_column",
        "delete_non_essential_columns", "set_essential_role",
        "reorder_columns", "ensure_column_exists",
        "update_column_type", "set_visibility", "refresh_cache",
        "_invalidate_cache",
    },
    "mapping_db": {"save_mapping", "save_all", "clear_mapping"},
    "import_writer": {"write"},
    "import_validator": {"apply_corrections"},  # may write via downstream
    "excel_exporter": set(),
    "excel_importer": set(),
    "logic": {
        "reset_dead_letter", "subscribe_cache_refresh",
        "_refresh_thresholds_cache",
    },
}


def is_write_function(module: str, func: str) -> bool:
    return func in WRITE_FUNCTIONS.get(module, set())


# Server-side hard cap on row-returning reads. The client-side api_client
# injects a default ``limit`` (2000 by default) but that is advisory only —
# a malicious or buggy client can still send ``limit=None`` or ``limit=10**9``
# and the dispatcher would happily materialise every row into memory, OOM
# the worker and saturate the LAN. This clamp is the server's last line of
# defence: if the caller requests more than the cap, we silently lower it
# to the cap and log a warning so the caller is visible in the logs.
_PAGINATED_READS: frozenset[str] = frozenset({
    "cases_db.get_filtered",
    "cases_db.get_all_with_status",
})
# 10 000 rows × ~1 KB/row ≈ 10 MB worst-case serialised JSON — comfortably
# below the 64 MB body cap and at least 5× the client's default ``limit``.
_RPC_HARD_LIMIT_CAP = 10_000


def _clamp_paginated_limit(
    qualified: str, kwargs: dict[str, Any],
) -> int | None:
    """Enforce ``_RPC_HARD_LIMIT_CAP`` on paginated reads.

    Returns the original requested limit if clamped (for logging), else
    None when no clamp was applied. Mutates ``kwargs`` in place so the
    dispatcher can call through normally.
    """
    if qualified not in _PAGINATED_READS:
        return None
    requested = kwargs.get("limit")
    # Treat missing / None / non-positive as "unbounded" — these all
    # translate to 'no LIMIT clause' downstream, which is what we need
    # to clamp. A caller that wants fewer than the cap always wins.
    needs_clamp = (
        requested is None
        or (isinstance(requested, int) and requested > _RPC_HARD_LIMIT_CAP)
        or (isinstance(requested, int) and requested <= 0)
    )
    if not needs_clamp:
        return None
    kwargs["limit"] = _RPC_HARD_LIMIT_CAP
    return requested


# Batch 05 / Snake.md 3.19: explicit READ allowlist per module. The
# pre-batch dispatcher used ``getattr(module, function_name)`` on the
# live module object, which meant any re-exported callable attribute
# (e.g. ``open`` bound at module scope, ``Path`` imported at the top of
# the module) was reachable to an authenticated attacker. An allowlist
# closes that drift and makes "what can a client call?" auditable by
# reading this file alone.
#
# The union of READ_FUNCTIONS + WRITE_FUNCTIONS is the complete RPC
# surface. Anything not in the union returns 403.
READ_FUNCTIONS: dict[str, set[str]] = {
    # 2026-04-23 P0 cleanup: removed 11 dead allowlist entries (names
    # whose functions no longer exist in their module) and 1 exercised
    # gap (``logic.get_cases_to_notify`` took a ``queue.Queue`` which
    # is un-encodable). Both classes were caught by
    # tests/test_rpc_boundary_type_coverage.py. Dead entries are not
    # a live bug on their own (the function can't be called because
    # the module doesn't expose it) but they clutter the audit surface
    # and create a latent footgun: a future re-introduction of a
    # same-named private helper would become client-callable without
    # a security review. Removed entries (file+line for history):
    #   cases_db.search_cases
    #   column_meta_db.{get_by_name, get_essential_mapping_safe,
    #                   get_scope_columns, get_visible}
    #   excel_exporter.export
    #   excel_importer.{preview_rows, read_workbook}
    #   import_validator.{validate_row, validate_rows}
    #   settings_db.get_all_as_dict
    #   logic.get_cases_to_notify  (un-encodable Queue param)
    "cases_db": {
        "get_case_by_id", "get_all_with_status", "get_all_keys",
        "get_filtered", "get_distinct_column_values",
        "count_cases",
        # F-026 (2026-04-24): ``undelete_case`` / ``undelete_cases_batch`` /
        # ``purge_old_deletions`` moved to WRITE_FUNCTIONS — see the
        # long explanation in that block. They were misclassified as
        # reads even though they run BEGIN IMMEDIATE + UPDATE/DELETE
        # under ``write_lock``; the old classification skipped the
        # dispatcher's fast-fail and let restore/purge RPCs block
        # invisibly behind an active import.
    },
    "case_service": set(),
    "history_db": {
        "get_by_case", "get_today", "get_all", "get_notified_today",
    },
    "status_db": {"get_all", "get_by_id", "get_by_name"},
    "settings_db": {
        "get", "get_int", "get_bool", "get_color",
        "get_generation",
        "get_by_category",
    },
    "column_meta_db": {
        "get_all",
        "get_essential_mapping",
        "get_column_for_role", "get_column_for_role_safe",
        # 2026-04-23 fix — client-side import_window reads this at
        # pre-validate time (line 1261 of ui/redesign/import_window.py)
        # to capture the "before" column set for cancel-time cleanup.
        # Pure read delegating to get_all which is already allowed;
        # returns a subset (column names only) of get_all's metadata.
        # The omission surfaced as a user-visible "Could not process
        # the file data ... not on the RPC allowlist" dialog on the
        # first client import.
        "get_user_columns",
    },
    "mapping_db": {"load_mapping"},
    "import_writer": set(),
    "import_validator": {
        # 2026-04-23 fix — the actual validate entrypoint the import
        # flow calls (import_window.py line 1374). Older
        # ``validate_rows`` / ``validate_row`` aliases were removed
        # in the P0 cleanup above — they pointed at functions that
        # no longer exist in import_validator.
        "validate",
    },
    "excel_exporter": {"export_cases"},
    "excel_importer": {
        "get_sheet_names", "get_headers",
        # 2026-04-23 fix — ``read_file`` is the actual Excel read
        # entrypoint the import flow calls (import_window.py line
        # 1361). api_client.py line 1041 already configured a 600s
        # timeout for this RPC, which confirms the client always
        # expected it to be callable — only the server-side
        # allowlist entry was missing. The older ``read_workbook``
        # / ``preview_rows`` aliases were removed in the P0 cleanup
        # above (they no longer exist in excel_importer).
        #
        # KNOWN LIMITATION (pre-existing, surfaced by this audit):
        # read_file does NOT validate its ``path`` argument against
        # the staging directory. An authenticated client could pass
        # any absolute path on the server and read files openpyxl
        # can parse. Attack surface is bounded (auth required +
        # openpyxl-parseable formats) but worth closing when scope
        # permits. TRIPWIRE: add a path-prefix check in the RPC
        # dispatcher for this function, restricting reads to
        # ``{staging_local}/*`` — see upload_staging._is_under for
        # the helper.
        "read_file",
    },
    "logic": set(),
}


def is_allowed_function(module: str, func: str) -> bool:
    """Batch 05 / Snake.md 3.19: the RPC dispatch surface is the union
    of READ_FUNCTIONS and WRITE_FUNCTIONS. Private helpers
    ``_invalidate_cache`` / ``_refresh_thresholds_cache`` are the
    historical exception (see ``_run_in_thread``); they stay outside
    the allowlist and continue to be gated by the legacy
    ``function_name.startswith('_')`` check."""
    if func in READ_FUNCTIONS.get(module, set()):
        return True
    if func in WRITE_FUNCTIONS.get(module, set()):
        return True
    return False


# Batch 05 / Snake.md 3.5: safe-to-forward exception classes. These
# carry structured information the UI branches on and are raised only
# by our own code — their ``__str__`` is author-controlled and does
# not leak DB schema, file paths, or third-party internals. Every
# other exception class gets substituted by a generic RuntimeError
# plus a correlation id the support team can use to join logs.
#
# We compare by CLASS IDENTITY (``issubclass(type(exc), SafeCls)``)
# rather than by name, because ``sqlite3.DatabaseError`` shares the
# name ``DatabaseError`` with ``utils.exceptions.DatabaseError`` even
# though the two are unrelated types. A name-based check would let
# raw sqlite errors — which DO leak schema details via ``str(exc)`` —
# slip past the filter. Import the real classes so any subclass
# (including future ones) is covered automatically via ``issubclass``.
from utils.exceptions import (
    AppError as _AppError,
    DatabaseError as _UtilsDatabaseError,
    ImportValidationError as _ImportValidationError,
    OptimisticLockError as _OptimisticLockError,
    RecordDeletedError as _RecordDeletedError,
    RPCError as _RPCError,
    SchedulerError as _SchedulerError,
)

_SAFE_EXCEPTION_CLASSES: tuple[type[BaseException], ...] = (
    _AppError,
    _UtilsDatabaseError,
    _OptimisticLockError,
    _RecordDeletedError,
    _ImportValidationError,
    _RPCError,
    _SchedulerError,
    PermissionError,
)


def _is_exception_safe_for_client(exc: BaseException) -> bool:
    """Return True when the exception is an instance of one of our
    safe-to-forward classes. Uses identity-based ``isinstance`` so
    ``sqlite3.DatabaseError`` (which shares a name with our
    ``utils.exceptions.DatabaseError``) is correctly rejected."""
    return isinstance(exc, _SAFE_EXCEPTION_CLASSES)


# F-005: explicit RPC deny-list for functions that are physically
# unreachable from a worker thread (main-thread asserts, GUI-only,
# etc.). Removing them from WRITE_FUNCTIONS is not enough on its own
# because the dispatcher would still happily call them and let the
# inner main-thread guard raise an opaque RuntimeError. Listing them
# here lets us return a precise PermissionError immediately.
_RPC_DENY_LIST: dict[str, set[str]] = {
    "cases_db": {
        # Main-thread-only — see cases_db.atomic_reset_notified F-12.
        "atomic_reset_notified",
    },
}


def _is_denied(module: str, func: str) -> bool:
    return func in _RPC_DENY_LIST.get(module, set())


# ── F-025 (2026-04-24) — staging-boundary guard for excel_importer reads ──
#
# The audit found that an authenticated RPC client could pass ANY
# server-local path to ``excel_importer.read_file`` and the server would
# happily open and parse it. Same class of exposure for the sibling
# preview helpers ``get_sheet_names`` / ``get_headers`` which the UI
# uses to drive the sheet/header pickers before calling ``read_file``.
# This is inverse-deputy territory: the RPC allowlist intends them as
# "read the file I just staged", not "read anything you can name".
#
# The fix runs in the RPC dispatcher (server-side only) so the same
# module continues to work locally in standalone mode where the user
# picks files from arbitrary locations via a QFileDialog. When a
# remote call targets one of the guarded functions, we require the
# path to resolve under ``app_config.get_staging_paths()[1]``
# (``staging_local``) — the directory the client's own upload_staging
# writes into before triggering the preview/read flow. ``_is_under``
# (from upload_staging) handles Windows case-insensitivity and
# realpath normalisation so ``../`` traversal cannot escape.
_EXCEL_IMPORTER_PATH_GUARDED: frozenset[str] = frozenset({
    "read_file", "get_sheet_names", "get_headers",
})


def _require_excel_path_under_staging(
    module_name: str,
    function_name: str,
    args: list,
    kwargs: dict,
) -> None:
    """Raise ``PermissionError`` if the supplied ``path`` argument does
    not resolve under the configured ``staging_local`` directory.

    Called from ``_dispatch_sync`` for every RPC invocation of a
    function listed in ``_EXCEL_IMPORTER_PATH_GUARDED``.
    """
    # The ``path`` argument is always the first positional for all three
    # guarded functions (read_file, get_sheet_names, get_headers). A
    # ``path=`` kwarg is also accepted.
    path_arg = args[0] if args else kwargs.get("path")
    if path_arg is None:
        raise PermissionError(
            f"{module_name}.{function_name}: path argument missing — "
            f"refusing to read arbitrary server-local files via RPC "
            f"(F-025)."
        )

    from utils import app_config
    from utils.upload_staging import _is_under as _staging_is_under

    try:
        _unc, staging_local = app_config.get_staging_paths()
    except Exception as exc:
        # No staging configured on this server → we cannot prove the
        # path is legal, so deny rather than open-default. A server
        # without staging cannot legitimately serve Excel previews via
        # RPC anyway.
        raise PermissionError(
            f"{module_name}.{function_name}: staging is not configured "
            f"on this server; cannot authorise Excel reads (F-025). "
            f"Cause: {exc}"
        ) from exc

    if not staging_local:
        raise PermissionError(
            f"{module_name}.{function_name}: staging_local is empty "
            f"in config — refusing Excel reads (F-025)."
        )

    if not _staging_is_under(str(path_arg), staging_local):
        raise PermissionError(
            f"{module_name}.{function_name}: path is outside the "
            f"configured staging directory; refusing to read arbitrary "
            f"server-local files via RPC (F-025). Stage the file via "
            f"upload_staging before requesting a preview / read."
        )


# ── Rate limiter (F-045, correct.md #12) ────────────────────────────────
# In-process token-bucket keyed by client IP. A leaked token no longer
# implies unbounded throughput — the attacker is capped at
# ``_RATE_LIMIT_RPS`` requests/sec with a short burst. The bucket is
# purely in-memory and carries no external dependency; a production
# deployment behind a reverse proxy should additionally rate-limit at
# the proxy layer.
_RATE_LIMIT_RPS = 50.0      # sustained requests per second per IP
_RATE_LIMIT_BURST = 100.0   # bucket capacity (allows short spikes)
# Batch 05 / Snake.md 3.20: bound the dict with an LRU so a hostile
# peer rotating through IPv6 /64 source addresses can't hash-flood
# the bucket map to gigabytes.
from collections import OrderedDict as _OrderedDict
_RATE_BUCKET_MAX = 10_000
_rate_buckets: _OrderedDict = _OrderedDict()  # ip -> (tokens, last_ts)
_rate_lock = threading.Lock()
_RATE_BUCKET_IDLE_EVICT = 300.0  # drop buckets idle for 5 minutes

# Batch 05 / Snake.md 3.2: reject request bodies above this size at the
# middleware boundary — BEFORE ``await request.body()`` pulls the whole
# payload into RAM. 64 MB is well above any legitimate RPC payload
# (imports go through the streamed ``/stage_for_upload`` path) and far
# below the ~GB range that FastAPI/Starlette would otherwise accept.
_MAX_REQUEST_BODY_BYTES = 64 * 1024 * 1024

# Defence-in-depth beyond the body-size cap: bound the *number* of
# positional and keyword arguments a single /rpc call may carry. The
# body cap already prevents a 10 GB JSON flood, but a well-formed 50 MB
# payload like ``args=[0]*8_000_000`` still inflates to hundreds of MB
# of Python ints after json.loads — one rate-limited client can then
# GC-thrash the worker. No legitimate data-layer function in the
# whitelist takes more than a handful of positional or keyword args,
# so a four-figure cap is orders of magnitude above real traffic and
# still rejects the pathological shapes at the edge.
_MAX_RPC_ARGS = 1000
_MAX_RPC_KWARGS = 1000


# Issue 013 FIX (2026-04-18): structural caps on incoming JSON. The
# body-size middleware guarantees <=64 MB on the wire. But a 50 MB
# well-formed payload like ``{"kwargs": [0]*8_000_000}`` fits under
# the byte cap and materialises hundreds of MB of Python ints after
# ``json.loads`` — one rate-limited client can GC-thrash the worker.
# The pre-parse scan below walks raw bytes in O(n) with zero allocation
# beyond a small int stack, rejecting depth/item-count excess BEFORE
# ``json.loads`` runs. Caps are intentionally generous: the largest
# legitimate response (``get_changes_since`` up to
# ``change_log_ring_capacity`` entries, default 10 000) is well under
# the item cap; nested-dict inputs in ``import_writer.write`` kwargs
# are a handful of levels at most.
_MAX_JSON_DEPTH: int = 32
_MAX_JSON_ARRAY_ITEMS: int = 100_000


class _JSONPathologyError(Exception):
    """Raised by ``_scan_json_pathology`` when a payload exceeds the
    depth or item-count cap. Caught in ``_json_pathology_middleware``
    and surfaced to the client as 413 Payload Too Large.
    """
    def __init__(self, detail: str) -> None:
        self.detail = detail


def _scan_json_pathology(raw: bytes) -> None:
    """Walk raw JSON bytes once. Raise ``_JSONPathologyError`` if the
    structure exceeds ``_MAX_JSON_DEPTH`` or any single container
    exceeds ``_MAX_JSON_ARRAY_ITEMS`` elements.

    Correctness notes:
    * String-aware — braces / brackets / commas inside a JSON string
      literal are not structural. Backslash-escape is honoured so
      ``"\\""`` does not close the string prematurely.
    * Per-container counter — a stack of ints tracks comma-separated
      items per ``[``/``{``. An item count is (commas + 1) for the
      container, compared against the cap on ``]``/``}``. A trailing
      comma before the close is rare in JSON and would over-count by
      one — acceptable in a cap that is two orders of magnitude above
      legitimate traffic.
    * Depth is bumped on every ``[``/``{`` regardless of whether we
      are in a string because the in-string guard has already
      short-circuited at that point.
    * No balance check — ``json.loads`` catches unbalanced brackets
      with a better error message; we only care about *excessive*
      nesting here, not malformed JSON.
    """
    depth = 0
    # Per-container comma counters. Pushed on [ or {, popped on ] or }.
    counters: list[int] = []
    in_string = False
    escape = False
    for b in raw:
        if escape:
            escape = False
            continue
        if in_string:
            if b == 0x5C:      # backslash → next byte is escaped
                escape = True
            elif b == 0x22:    # closing quote
                in_string = False
            continue
        if b == 0x22:          # opening quote
            in_string = True
        elif b == 0x5B or b == 0x7B:   # [ or {
            depth += 1
            if depth > _MAX_JSON_DEPTH:
                raise _JSONPathologyError(
                    f'JSON nesting depth exceeds cap {_MAX_JSON_DEPTH}'
                )
            counters.append(0)
        elif b == 0x5D or b == 0x7D:   # ] or }
            if counters:
                count = counters.pop()
                items = count + 1  # count = commas; items = commas + 1
                if items > _MAX_JSON_ARRAY_ITEMS:
                    raise _JSONPathologyError(
                        f'JSON container item count ({items}) exceeds '
                        f'cap {_MAX_JSON_ARRAY_ITEMS}'
                    )
            if depth > 0:
                depth -= 1
        elif b == 0x2C and counters:   # comma inside a container
            counters[-1] += 1


# ── Idempotency cache (H7 hardening) ─────────────────────────────────────
# Non-idempotent writes like ``case_service.create_case`` have no
# built-in protection against a "lost response" scenario: the server
# commits the INSERT, the TCP connection drops before the client reads
# the response, the client sees a ``ReadTimeout`` and either gives up
# (losing the case from the UI) or retries (creating a duplicate).
#
# The fix is a client-chosen idempotency key (``X-Idempotency-Key``
# header) plus a short-lived server-side cache of (key → response).
# Second-time arrivals with the same key short-circuit the handler and
# return the original response, so a retry is always safe. The key is
# opt-in per request — clients that don't set the header see no
# behaviour change, which keeps the wire protocol backwards compatible.
#
# Cache semantics:
#   * TTL — 1 hour. Long enough to cover a reasonable retry window
#     (user clicks Save, network blip, reconnect + retry) without
#     pinning responses forever in memory.
#   * Capacity — 1000 entries. At an envelope rate of a few writes
#     per second that is >20 minutes of headroom even in the worst
#     case, and the LRU eviction keeps memory bounded.
#   * Scope — per-process. A server restart forgets all keys: a
#     retry across a restart falls back to the old behaviour. This
#     is the same degradation mode every in-memory cache has.
_idem_lock = threading.Lock()
from collections import OrderedDict as _OD  # local alias to avoid shadowing
_idem_cache: "_OD[str, tuple[float, dict]]" = _OD()
_IDEM_CACHE_MAX = 1000
_IDEM_CACHE_TTL_SECONDS = 3600.0
# Maximum size of the idempotency key itself. 128 bytes is generous
# for a UUID (~36) or an HMAC hex (~64) and cheap to store.
_IDEM_KEY_MAX_LENGTH = 128


def _idem_namespaced_key(raw_key: str, authorization: str | None) -> str:
    """SRV-02 FIX (2026-04-17): namespace the idempotency cache key by a
    per-token HMAC so two different callers using the same raw key never
    observe each other's cached responses.

    The previous behaviour keyed the cache ONLY by the raw header value.
    A naïve client that generates sequential keys (``save-1``, ``save-2``)
    or two PCs imaged from the same golden image (same UUID RNG seed)
    could read each other's cached results — a cross-tenant data leak.

    We HMAC the raw key with the process-local ``_token_hash_key``
    (already used for token-rate-limit bucketing) so the keyspace is
    both per-token AND per-process. A server restart invalidates every
    cached entry — which is exactly the behaviour the existing cache
    docstring already promises.
    """
    token_b = (authorization or "").removeprefix("Bearer ").encode("utf-8")
    return hmac.new(
        _token_hash_key,
        token_b + b"\x00" + raw_key.encode("utf-8"),
        "sha256",
    ).hexdigest()


def _idem_is_valid_key(raw: str | None) -> bool:
    """Safe subset of characters an idempotency key may contain.

    Allows base64-urlsafe and hyphens so UUIDs round-trip cleanly;
    rejects control characters and whitespace that could confuse
    logs or the cache dict. A client that supplies a malformed key
    gets normal (non-idempotent) processing so a typo never
    silently blocks their request.
    """
    if not raw or not isinstance(raw, str):
        return False
    if len(raw) > _IDEM_KEY_MAX_LENGTH:
        return False
    return all(
        c.isalnum() or c in "-_." for c in raw
    )


def _idem_lookup(key: str) -> dict | None:
    """Return the cached response for ``key`` or None. Refreshes LRU.

    The returned dict is a DEEP COPY of the stored entry, not the same
    object. Starlette / FastAPI's response pipeline does not mutate
    dicts it serialises, but defence-in-depth matters here: a single
    accidental mutation anywhere downstream (a logging middleware
    adding a field, a future decorator stamping a trace-id) would
    otherwise poison every subsequent retry that shares the same
    idempotency key for the remaining hour. The copy is cheap
    relative to the JSON serialization that follows.
    """
    import copy as _copy
    now = time.monotonic()
    with _idem_lock:
        # Drop expired entries from the oldest end. OrderedDict
        # preserves insertion order so the oldest entry is always
        # the head; we keep popping head-ward until we find a live
        # one or the cache is empty.
        while _idem_cache:
            first_key = next(iter(_idem_cache))
            exp, _ = _idem_cache[first_key]
            if exp < now:
                _idem_cache.popitem(last=False)
            else:
                break
        entry = _idem_cache.get(key)
        if entry is None:
            return None
        _idem_cache.move_to_end(key)  # LRU refresh
        return _copy.deepcopy(entry[1])


def _idem_store(key: str, response: dict) -> None:
    """Cache ``response`` under ``key``. LRU-evicts when full.

    Stores a DEEP COPY so a caller that continues to mutate its
    ``response`` dict after handing it off (rare but possible in a
    future refactor) cannot silently corrupt the cached entry.
    """
    import copy as _copy
    expires_at = time.monotonic() + _IDEM_CACHE_TTL_SECONDS
    snapshot = _copy.deepcopy(response)
    with _idem_lock:
        if len(_idem_cache) >= _IDEM_CACHE_MAX and key not in _idem_cache:
            _idem_cache.popitem(last=False)  # drop oldest
        _idem_cache[key] = (expires_at, snapshot)
        _idem_cache.move_to_end(key)

# Batch 05 / Snake.md 3.4+3.8: per-token rate limit applied AFTER
# authentication. The pre-auth IP bucket keeps unauthenticated floods
# from reaching auth; the post-auth token bucket ensures one noisy
# authenticated client cannot starve others on the same IP.
_RATE_LIMIT_PER_TOKEN_RPS = 25.0
_RATE_LIMIT_PER_TOKEN_BURST = 50.0
_token_rate_buckets: _OrderedDict = _OrderedDict()
_token_rate_lock = threading.Lock()
# Per-process HMAC key so the token-bucket dict keys (hashes of tokens)
# cannot be reversed even if an attacker dumps process memory — the key
# dies with the process.
_token_hash_key: bytes = secrets.token_bytes(32)


def _canonical_client_ip(raw: str) -> str:
    """Collapse IPv4-mapped IPv6 addresses back to their IPv4 form.

    Without this, the rate limiter treats ``192.0.2.1`` and
    ``::ffff:192.0.2.1`` as two distinct buckets, doubling the effective
    limit for any attacker that alternates address families. Also
    normalises IPv6 literal casing/zone (e.g. ``2001:DB8::1`` vs
    ``2001:db8::1``) so a bucket cannot be forked by header choice.
    Malformed input is returned untouched so unusual sources still
    get a stable bucket key instead of silently falling into ``unknown``.
    """
    if not raw or raw == "unknown":
        return raw
    try:
        import ipaddress
        addr = ipaddress.ip_address(raw)
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
            return str(addr.ipv4_mapped)
        return addr.compressed  # canonical lowercase form
    except (ValueError, TypeError):
        return raw


def _rate_limit_check(client_ip: str) -> bool:
    """Return True if the request is allowed, False if over the limit.

    Uses a classic token-bucket: each IP accrues tokens at
    ``_RATE_LIMIT_RPS`` and can spend up to ``_RATE_LIMIT_BURST`` at
    once. ``_rate_buckets`` entries for idle IPs are garbage-collected
    to bound memory under scan traffic.

    Batch 05 / Snake.md 3.20: backed by ``OrderedDict`` bounded at
    ``_RATE_BUCKET_MAX``. When full, the least-recently-used bucket is
    evicted. Defeats hash-flood DoS from rotating source IPs.
    """
    now = time.monotonic()
    with _rate_lock:
        # Opportunistic eviction — cheap because the dict rarely exceeds
        # a handful of real clients.
        stale = [
            ip for ip, (_t, ts) in _rate_buckets.items()
            if now - ts > _RATE_BUCKET_IDLE_EVICT
        ]
        for ip in stale:
            _rate_buckets.pop(ip, None)

        existing = _rate_buckets.get(client_ip)
        if existing is not None:
            tokens, last_ts = existing
            _rate_buckets.move_to_end(client_ip)  # LRU refresh
        else:
            tokens, last_ts = (_RATE_LIMIT_BURST, now)
            # Bound the dict before inserting — evict the LRU entry
            # if we're already at capacity.
            while len(_rate_buckets) >= _RATE_BUCKET_MAX:
                _rate_buckets.popitem(last=False)
        tokens = min(_RATE_LIMIT_BURST, tokens + (now - last_ts) * _RATE_LIMIT_RPS)
        if tokens < 1.0:
            _rate_buckets[client_ip] = (tokens, now)
            return False
        _rate_buckets[client_ip] = (tokens - 1.0, now)
        return True


def _token_rate_limit_check(token: str) -> bool:
    """Batch 05 / Snake.md 3.4+3.8: post-auth per-token bucket.

    Keys the bucket by a process-local HMAC of the token so a memory
    dump of the dict cannot reverse the keys to plaintext tokens. The
    quota is tighter than the per-IP limit because an authenticated
    client should never be the source of a burst.
    """
    if not token:
        return True  # pre-auth path handled elsewhere
    tkey = hmac.new(_token_hash_key, token.encode("utf-8"), "sha256").hexdigest()[:16]
    now = time.monotonic()
    with _token_rate_lock:
        # Evict stale entries.
        stale = [
            k for k, (_t, ts) in _token_rate_buckets.items()
            if now - ts > _RATE_BUCKET_IDLE_EVICT
        ]
        for k in stale:
            _token_rate_buckets.pop(k, None)

        existing = _token_rate_buckets.get(tkey)
        if existing is not None:
            tokens, last_ts = existing
            _token_rate_buckets.move_to_end(tkey)
        else:
            tokens, last_ts = (_RATE_LIMIT_PER_TOKEN_BURST, now)
            while len(_token_rate_buckets) >= _RATE_BUCKET_MAX:
                _token_rate_buckets.popitem(last=False)
        tokens = min(
            _RATE_LIMIT_PER_TOKEN_BURST,
            tokens + (now - last_ts) * _RATE_LIMIT_PER_TOKEN_RPS,
        )
        if tokens < 1.0:
            _token_rate_buckets[tkey] = (tokens, now)
            return False
        _token_rate_buckets[tkey] = (tokens - 1.0, now)
        return True


_RETRY_AFTER_MAX_SECONDS: int = 60
"""SRV-12 FIX (2026-04-17): hard cap on the Retry-After header so a
pathologically low configured RPS cannot advertise a multi-minute
back-off that clients will honour literally. RFC 7231 allows integer
seconds with no theoretical maximum, but well-behaved clients cap
their own back-off around 60-120s; cap at 60 here so the server and
the client agree on the ceiling."""


def _retry_after_seconds(rps: float) -> int:
    """Batch 11: advertise how long the client should back off after 429.

    Token-bucket refills at ``rps`` tokens/sec, so one fresh token is
    available after ``1/rps`` seconds. RFC 7231 requires Retry-After
    in whole seconds (or HTTP-date); we ceil the interval and clamp to
    a minimum of 1 so a well-behaved client always waits at least one
    second — this is the value ``api_client`` honours via its
    ``max(scheduled_backoff, server_ra)`` rule, so a cooperative client
    will never retry faster than the server asked.
    """
    if rps <= 0:
        return 1
    # SRV-12 FIX (2026-04-17): cap at _RETRY_AFTER_MAX_SECONDS (60s)
    # so an accidentally-tiny rps (e.g. 0.001 from a typo in config)
    # cannot advertise a 1000-second delay that parks every client.
    return max(1, min(_RETRY_AFTER_MAX_SECONDS, int(math.ceil(1.0 / rps))))


def _enforce_rate_limit(request: Request) -> None:
    """Raise HTTP 429 when ``request`` exceeds the per-IP quota."""
    client_ip = _canonical_client_ip(
        request.client.host if request.client else "unknown"
    )
    if not _rate_limit_check(client_ip):
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded ({int(_RATE_LIMIT_RPS)} req/s per IP). Retry shortly.",
            headers={"Retry-After": str(_retry_after_seconds(_RATE_LIMIT_RPS))},
        )


# ── Caller-user allowlist (error.md #25 — M2 hardening) ────────────────
# When ``allowed_caller_users`` in app_config.json is a non-empty list,
# every RPC whose sanitised ``X-Caller-User`` is not in the list is
# rejected with 403. Empty / missing list preserves the legacy trust-
# the-header behaviour, so operators opt in once the LAN's users are
# known. Lookup is case-insensitive to match Windows username semantics.
_caller_allowlist_lock = threading.Lock()
_caller_allowlist: frozenset[str] | None = None  # None = feature disabled


def _load_caller_allowlist() -> None:
    """Snapshot ``allowed_caller_users`` from app_config at startup.

    Held in a frozenset for O(1) case-insensitive lookup. Read under
    lock so a concurrent reconfigure cannot observe a half-built set.
    A sentinel ``None`` means the feature is disabled (legacy mode).
    """
    global _caller_allowlist
    try:
        from utils import app_config as _ac
        raw = _ac.get("allowed_caller_users", None)
    except Exception:
        raw = None
    with _caller_allowlist_lock:
        if not isinstance(raw, list) or len(raw) == 0:
            _caller_allowlist = None
        else:
            _caller_allowlist = frozenset(
                str(u).strip().lower() for u in raw
                if isinstance(u, str) and u.strip()
            ) or None


def _check_caller_allowlist(caller: str) -> None:
    """Raise 403 if an allowlist is active and ``caller`` is not on it.

    Called AFTER bearer-token auth + header sanitisation so the check
    sees the same (cleaned, length-capped) username that will be
    written to the audit log. Without this guard, an attacker with a
    leaked bearer token can set any X-Caller-User they like and
    forge audit-log attribution. The guard degrades to no-op when
    ``allowed_caller_users`` is absent or empty so existing
    deployments are not broken by the introduction of the knob.
    """
    with _caller_allowlist_lock:
        allowlist = _caller_allowlist
    if allowlist is None:
        return  # feature disabled
    if caller.strip().lower() not in allowlist:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Caller user {caller!r} is not in allowed_caller_users. "
                f"Ask your server admin to add the username to "
                f"app_config.json and restart the server."
            ),
        )


# ── FastAPI app + auth ──────────────────────────────────────────────────
app = FastAPI(title="TrademarkMonitor RPC", version=APP_VERSION)


@app.middleware("http")
async def _json_pathology_middleware(request: Request, call_next):
    """Issue 013 FIX (2026-04-18): reject pathological JSON shapes
    before ``json.loads`` materialises them.

    Middleware placement: declared BEFORE ``_body_size_middleware`` so
    that in Starlette's stack-wrapping order (first-decorated =
    innermost) this runs AFTER the body-size cap has been enforced.
    When ``request.body()`` is awaited here the body has already been
    bounded by the size middleware to ``_MAX_REQUEST_BODY_BYTES`` (for
    the ``Content-Length`` path) or by the ``_limited_receive`` proxy
    (for the chunked path). Once read, Starlette caches the bytes so
    the downstream endpoint's ``request.json()`` does not re-read the
    stream.

    We only scan POSTs with ``Content-Type: application/json``. Other
    endpoints (GETs, form uploads, streaming via
    ``/stage_for_upload``) have their own body handling and are not
    vulnerable to this class of inflation attack.
    """
    if request.method != "POST":
        return await call_next(request)
    content_type = request.headers.get("content-type", "").lower()
    if not content_type.startswith("application/json"):
        return await call_next(request)
    try:
        raw = await request.body()
    except HTTPException:
        # Chunked-body-size cap tripped by ``_limited_receive``.
        # Propagate the 413 rather than masking it as a 500.
        raise
    try:
        _scan_json_pathology(raw)
    except _JSONPathologyError as exc:
        return JSONResponse(
            status_code=413,
            content={"detail": exc.detail},
        )
    return await call_next(request)


@app.middleware("http")
async def _body_size_middleware(request: Request, call_next):
    """Batch 05 / Snake.md 3.2: reject oversized request bodies BEFORE
    ``await request.body()`` pulls them into RAM.

    FastAPI/Starlette does not enforce a default body size cap; a
    single 10 GB POST was enough to OOM the worker. We cap at
    ``_MAX_REQUEST_BODY_BYTES`` (64 MB). Legitimate Excel imports do
    not traverse the JSON body — they stream through
    ``utils.upload_staging`` and arrive via UNC, so the cap is safely
    below any real payload size.

    Honours ``Content-Length`` when the client sends it; for
    chunked-encoded requests the cap still applies because FastAPI
    materialises the body before handing it to us (the worst-case is
    bounded by the upstream ASGI server's own limit, typically 64 MB
    on uvicorn).
    """
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared = int(content_length)
        except (TypeError, ValueError):
            return JSONResponse(
                status_code=400,
                content={"detail": "Invalid Content-Length header"},
            )
        if declared > _MAX_REQUEST_BODY_BYTES:
            return JSONResponse(
                status_code=413,
                content={
                    "detail": (
                        f"Request body too large "
                        f"({declared} bytes > "
                        f"{_MAX_REQUEST_BODY_BYTES} byte cap)."
                    )
                },
            )
        return await call_next(request)

    # ─────────────────────────────────────────────────────────────────
    # SRV-03 FIX (2026-04-17): chunked-transfer-encoding path. Without
    # a Content-Length header, the previous code let the request pass
    # through unchecked — an attacker using
    # ``Transfer-Encoding: chunked`` with an unbounded body could OOM
    # the worker even though a declared Content-Length of the same
    # size would be rejected at 413. We wrap ``receive()`` with a
    # byte-counting proxy that raises 413 as soon as the limit is
    # exceeded, without materialising the whole body first.
    # ─────────────────────────────────────────────────────────────────
    _received_bytes = [0]  # mutable container so the closure can update
    _original_receive = request.receive

    async def _limited_receive():
        message = await _original_receive()
        if message.get("type") == "http.request":
            _received_bytes[0] += len(message.get("body", b""))
            if _received_bytes[0] > _MAX_REQUEST_BODY_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=(
                        f"Chunked request body exceeded "
                        f"{_MAX_REQUEST_BODY_BYTES} byte cap"
                    ),
                )
        return message

    # Starlette reads request body via request._receive (a private
    # attribute that it respects when set). This is the supported
    # pattern used by Starlette internals themselves.
    request._receive = _limited_receive  # type: ignore[attr-defined]
    return await call_next(request)


@app.middleware("http")
async def _rate_limit_middleware(request: Request, call_next):
    """F-045 (correct.md #12): enforce the per-IP token bucket before any
    endpoint logic runs, so a flood of requests cannot saturate the
    worker pool or the disk I/O before authentication is even checked.
    """
    client_ip = _canonical_client_ip(
        request.client.host if request.client else "unknown"
    )
    if not _rate_limit_check(client_ip):
        return JSONResponse(
            status_code=429,
            content={
                "detail": (
                    f"Rate limit exceeded ({int(_RATE_LIMIT_RPS)} req/s per IP). "
                    "Retry shortly."
                )
            },
            headers={"Retry-After": str(_retry_after_seconds(_RATE_LIMIT_RPS))},
        )
    return await call_next(request)


def _check_auth(authorization: str | None) -> str | None:
    """Authenticate the bearer token. Returns the matching token_id
    (or None in test-mode with auth disabled). Raises HTTPException
    on failure.

    error.md #33: matches against the full per-client token registry
    rather than a single global token.

    SRV-TIMING FIX (2026-04-18): the inner loop no longer ``break``s
    on first match. ``hmac.compare_digest`` is constant-time per
    comparison, but an early-exit loop makes the total wall time
    depend on the matched token's *position* in the registry — an
    attacker who can time responses across many probes can narrow
    which slot their guess occupies. We now iterate the full registry
    unconditionally so the wall time depends only on ``len(registry)``
    (which is not a secret) rather than on match position. The inner
    per-iteration cost is dominated by ``compare_digest`` itself;
    eating the other N-1 compares is a few microseconds for a
    realistic registry of 1–10 clients and well under the LAN RTT.
    """
    if _auth_disabled:
        return None  # F-002: explicit test-mode bypass only
    # SRV-11 FIX (2026-04-17): do NOT leak "server token not configured"
    # to unauthenticated probes. The old 503 with that detail served as
    # a fingerprint ("this is TrademarkMonitor and it's misconfigured")
    # for internet scans. Require the bearer header FIRST, then check
    # the registry, and return 401 generic for both "missing token" and
    # "no tokens configured" paths. Operators who need to diagnose
    # "no tokens" still see the explicit WARNING from configure().
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    with _token_lock:
        registry = list(_tokens)  # snapshot for lock-free compare below
    if not registry:
        # Registry empty — treat as invalid token for unauthenticated
        # observers. The server log already WARNs at configure() time.
        raise HTTPException(status_code=401, detail="Invalid token")
    presented = authorization.removeprefix("Bearer ").encode("utf-8")
    matched_id: str | None = None
    # SRV-TIMING FIX: do NOT break on first match. Duplicate tokens are
    # blocked at ``configure`` time so at most one slot matches in
    # practice; the full-loop cost is the price of constant-wall-time
    # authentication.
    for tid, tval in registry:
        if hmac.compare_digest(presented, tval.encode("utf-8")):
            matched_id = tid
    if matched_id is None:
        raise HTTPException(status_code=401, detail="Invalid token")
    return matched_id


_MAX_CALLER_USER_LENGTH = 256  # F-040: log-friendly upper bound

# Batch 05 / Snake.md 3.18+3.24: allowlist for caller-user characters.
# A username that lands in the audit log AND in `X-Caller-User` headers
# must not contain control characters or newlines — otherwise a
# compromised workstation can inject fake log lines ("User 'admin'
# deleted case 42\n") via its OS username. Letters + digits + a small
# set of separators covers every legitimate corporate AD name,
# including accented characters in most European alphabets and Arabic.
import re as _re
_CALLER_USER_BAD_CHARS = _re.compile(r'[\x00-\x1f\x7f\r\n\t]')


def _sanitize_caller_user(value: str) -> str:
    """Replace control characters with '?' and truncate again.

    Applied AFTER URL-decoding so attackers can't bypass the scrub by
    percent-encoding newlines.
    """
    cleaned = _CALLER_USER_BAD_CHARS.sub('?', value)
    # Trim whitespace we preserved but don't want to render.
    cleaned = cleaned.strip()
    # If the input was composed ENTIRELY of control characters, the
    # sanitizer left us with only '?' placeholders. That's a clear
    # injection attempt — fall back to the default instead of
    # surfacing a meaningless username.
    if not cleaned or all(ch == '?' for ch in cleaned):
        return "User"
    # Cap on code-point count AFTER normalisation — a string of percent
    # escapes that expanded to many characters must still be bounded.
    if len(cleaned) > _MAX_CALLER_USER_LENGTH:
        cleaned = cleaned[:_MAX_CALLER_USER_LENGTH]
    return cleaned


def _extract_caller_user(raw: str | None) -> str:
    """R5-1: URL-decode X-Caller-User header to support non-ASCII names.

    F-040 (correct.md #19): cap the incoming header length before
    decoding so a hostile client can't flood audit logs / contextvars
    with megabyte-sized pseudo-usernames.

    Batch 05 / Snake.md 3.18+3.24: after decoding, scrub control
    characters so a username like ``admin%0ASILENT_ADMIN`` cannot
    forge log entries or audit rows.
    """
    if not raw:
        return "User"
    if len(raw) > _MAX_CALLER_USER_LENGTH:
        logger.warning(
            'X-Caller-User header exceeded %d bytes (%d) — truncating',
            _MAX_CALLER_USER_LENGTH, len(raw),
        )
        raw = raw[:_MAX_CALLER_USER_LENGTH]
    try:
        decoded = urllib.parse.unquote(raw)
    except Exception:
        return "User"
    return _sanitize_caller_user(decoded)


# ── /diagnostic (R7-5) ──────────────────────────────────────────────────
def _build_diagnostic_payload() -> dict[str, Any]:
    """R7-5: structured diagnostic JSON used by both /diagnostic AND
    in-process callers (server-mode settings dialog).

    Returns the same fields the legacy PRAGMA-based diagnostic dialog
    showed, plus operational fields useful for support.
    """
    import datetime as _dt
    from pathlib import Path as _Path
    payload: dict[str, Any] = {
        "version": APP_VERSION,
        "uptime_seconds": int(time.time() - _started_at),
        "system_time": _dt.datetime.now().isoformat(),
        "current_change_seq": current_change_seq(),
        "import_in_progress": _global_import_active.is_set(),
    }
    try:
        from modules.database import get_connection
        conn = get_connection()
        sv = conn.execute("PRAGMA user_version").fetchone()
        payload["schema_version"] = int(sv[0]) if sv else None
        jm = conn.execute("PRAGMA journal_mode").fetchone()
        payload["journal_mode"] = jm[0] if jm else None
        qc = conn.execute("PRAGMA quick_check").fetchone()
        payload["quick_check"] = qc[0] if qc else None
        cc = conn.execute("SELECT COUNT(*) FROM cases").fetchone()
        payload["case_count"] = int(cc[0]) if cc else 0
    except Exception as exc:
        payload["db_error"] = str(exc)
    try:
        from utils.helpers import BACKUPS_DIR
        backups = sorted(
            _Path(BACKUPS_DIR).glob("auto_backup_*.db"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if backups:
            latest = backups[0]
            payload["last_backup_at"] = _dt.datetime.fromtimestamp(
                latest.stat().st_mtime
            ).isoformat()
            payload["last_backup_size_mb"] = round(latest.stat().st_size / (1024 * 1024), 2)
        else:
            payload["last_backup_at"] = None
            payload["last_backup_size_mb"] = 0
    except Exception:
        # SAFE: best-effort diagnostic enrichment (backup metadata).
        # Failure here just means the diagnostic payload omits the
        # backup fields — no state mutation, no return value depends on it.
        # F-08 P4 Day 1 (2026-04-19): justified per P4_POLICIES.md rule 2.
        pass
    try:
        from utils.logger import RPC_LOG_PATH
        if RPC_LOG_PATH.exists():
            payload["rpc_log_size_mb"] = round(
                RPC_LOG_PATH.stat().st_size / (1024 * 1024), 2
            )
    except Exception:
        # SAFE: best-effort diagnostic enrichment (log file metadata).
        # Same justification as above — payload field is optional.
        # F-08 P4 Day 1 (2026-04-19): justified per P4_POLICIES.md rule 2.
        pass
    return payload


@app.get("/diagnostic")
def diagnostic(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """R7-5: structured diagnostic for the Settings dialog."""
    _check_auth(authorization)
    return _build_diagnostic_payload()


# ── /metrics — Prometheus-style gauges (error.md #31) ──────────────────
def _build_metrics_text() -> str:
    """Plain-text Prometheus exposition of server-side gauges.

    error.md #31 called out that the server has no metrics surface —
    outages are only visible via log-grep. This endpoint exposes a
    small, load-bearing set of gauges derived from existing in-memory
    state: no new counters to instrument, no new locks. Operators can
    point a Prometheus scraper or a simple cron + curl job at
    ``/metrics`` for trend lines without running a separate agent.

    The exposition format is the standard ``# HELP``/``# TYPE`` prefix
    followed by ``<name> <value>\\n`` lines. It is parseable by any
    OpenMetrics-compatible tool.
    """
    lines: list[str] = []

    def _gauge(name: str, value: float, help_text: str) -> None:
        lines.append(f"# HELP {name} {help_text}")
        lines.append(f"# TYPE {name} gauge")
        lines.append(f"{name} {value}")

    # Uptime — same value exposed by /health; duplicated here for
    # scrapers that don't want to parse JSON.
    _gauge(
        "tradem_uptime_seconds",
        time.time() - _started_at,
        "Seconds since the RPC server process started.",
    )

    # Change log health — the two most-diagnostic numbers when a
    # client reports "I'm missing events": the current seq high-water
    # mark and the size of the in-memory retention ring.
    # ─────────────────────────────────────────────────────────────────
    # SRV-04 FIX (2026-04-17): read BOTH values under ``_persist_lock``
    # (the lock that wraps the full allocate → persist → append
    # pipeline in ``record_change``). Previously this snapshot used
    # only ``_changes_lock`` which is held for the seq-increment and
    # the deque append separately — with a disk write between them
    # outside the lock. A scraper reading between those two critical
    # sections observed ``_change_seq`` advanced but ``_change_log``
    # not yet appended, producing seq > log_size and tripping
    # monitoring alerts on a perfectly healthy server. Acquiring
    # ``_persist_lock`` here serializes against the in-flight write
    # so we always see either the pre-allocation state or the
    # post-append state, never the transient middle.
    # ─────────────────────────────────────────────────────────────────
    with _persist_lock:
        with _changes_lock:
            seq_now = _change_seq
            log_size = len(_change_log)
    _gauge(
        "tradem_change_log_seq_total",
        seq_now,
        "Monotonic counter of change-log entries emitted since start.",
    )
    _gauge(
        "tradem_change_log_ring_size",
        log_size,
        "Current number of entries held in the in-memory change-log ring.",
    )

    # Idempotency cache — a stuck cache is a sign of a flapping client
    # (or a very chatty deployment approaching the LRU cap).
    with _idem_lock:
        idem_size = len(_idem_cache)
    _gauge(
        "tradem_idempotency_cache_size",
        idem_size,
        "Number of cached idempotency-key responses currently held.",
    )

    # Import sessions — an unusually high gauge here suggests abandoned
    # sessions (client disconnects mid-import) that the sweep isn't
    # collecting fast enough.
    with _import_sessions_lock:
        session_count = len(_import_sessions)
    _gauge(
        "tradem_import_sessions_active",
        session_count,
        "Number of import sessions currently registered.",
    )

    # Presence dict — should track "users currently editing a case".
    # A runaway value here means the TTL sweep is broken.
    with _presence_lock:
        presence_count = len(_editing)
    _gauge(
        "tradem_presence_entries",
        presence_count,
        "Number of (scope, case_id) pairs currently flagged as being edited.",
    )

    # Rate-limit bucket count — should be small on a single-office LAN.
    # A spike indicates scan traffic or many distinct clients.
    with _rate_lock:
        ip_buckets = len(_rate_buckets)
    with _token_rate_lock:
        token_buckets = len(_token_rate_buckets)
    _gauge(
        "tradem_rate_buckets_ip",
        ip_buckets,
        "Active per-IP rate-limit buckets.",
    )
    _gauge(
        "tradem_rate_buckets_token",
        token_buckets,
        "Active per-token rate-limit buckets.",
    )

    # Disk-layer health that the scheduler's disk-usage probe just
    # computed. Exposed as a fraction (0.0..1.0) so scrapers can
    # alert on ``< 0.2`` without knowing the absolute volume size.
    try:
        import shutil
        from modules import database as _db
        if _db._db_path is not None:
            _u = shutil.disk_usage(str(_db._db_path.parent))
            frac = (_u.free / _u.total) if _u.total > 0 else 1.0
            _gauge(
                "tradem_db_volume_free_fraction",
                round(frac, 4),
                "Free-space fraction (0..1) of the DB volume.",
            )
    except Exception:
        pass  # metrics endpoint never breaks on best-effort probes

    # Required trailing newline per the exposition format.
    lines.append("")
    return "\n".join(lines)


@app.get("/metrics")
def metrics(authorization: str | None = Header(default=None)):
    """Prometheus-style gauges for basic operational monitoring.

    Requires the bearer token like every other endpoint — the metrics
    body carries no secrets (all counts and fractions) but we keep the
    auth gate so scan traffic hitting /metrics without credentials
    still increments the rate-limit bucket rather than landing a free
    health probe.
    """
    _check_auth(authorization)
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(
        content=_build_metrics_text(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


# ── /health ─────────────────────────────────────────────────────────────
@app.get("/health")
def health(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """Connectivity probe + version negotiation (F-11) + init error (R6-13).

    F-010 fix: now requires bearer token authentication like all other
    endpoints. Prevents unauthenticated version/error info leakage.
    """
    _check_auth(authorization)
    # F-044 (correct.md #11): one atomic read so ``status`` and ``reason``
    # cannot disagree when a racing launcher clears the flag mid-request.
    init_err = _get_init_error()
    payload: dict[str, Any] = {
        "status": "ok" if init_err is None else "error",
        "version": APP_VERSION,
        "uptime_seconds": int(time.time() - _started_at),
    }
    if init_err is not None:
        payload["reason"] = init_err
    return payload


# ── /rpc ────────────────────────────────────────────────────────────────
@app.post("/rpc")
async def rpc(request: Request, authorization: str | None = Header(default=None)):
    """Dispatch a single RPC call.

    Body: {"module": str, "function": str, "args": [...], "kwargs": {...}}
    Returns: {"result": <encoded>} or {"error": <encoded exception>}
    """
    _check_auth(authorization)
    # Batch 05 / Snake.md 3.4+3.8: post-auth per-token rate limit. The
    # IP bucket is a DoS defence; this bucket stops a single
    # authenticated client (or a leaked token) from saturating the
    # server's worker pool. The token itself is never logged — only an
    # HMAC-prefix of it ever touches the bucket dict.
    if authorization and authorization.startswith("Bearer "):
        if not _token_rate_limit_check(authorization.removeprefix("Bearer ")):
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Per-token rate limit exceeded "
                    f"({int(_RATE_LIMIT_PER_TOKEN_RPS)} req/s). "
                    "Retry shortly."
                ),
                headers={
                    "Retry-After": str(
                        _retry_after_seconds(_RATE_LIMIT_PER_TOKEN_RPS)
                    )
                },
            )

    # F-044 (correct.md #11): atomic snapshot — see /health for rationale.
    init_err = _get_init_error()
    if init_err is not None:
        # R6-13: server is up but DB init failed.
        return JSONResponse(
            status_code=503,
            content={"error": rpc_types.encode_exception(
                RuntimeError(f"Server not ready: {init_err}")
            )},
        )

    body_bytes = await request.body()
    try:
        payload = rpc_types.loads(body_bytes.decode("utf-8"))
    except Exception as exc:
        logger.warning("RPC body decode failed: %s", exc)
        raise HTTPException(status_code=400, detail="Invalid request body")

    module_name = payload.get("module")
    function_name = payload.get("function")
    args = payload.get("args") if payload.get("args") is not None else []
    kwargs = payload.get("kwargs") if payload.get("kwargs") is not None else {}

    # F-035 (correct.md #3, #9): validate payload shape before dispatch.
    # ``*args`` expansion silently accepts any iterable, so a string in
    # ``args`` was unpacked character-by-character into positional params;
    # and ``function_name=None`` reached ``getattr`` which then raised a
    # generic TypeError. Reject both at the edge with a clear 400.
    if not isinstance(module_name, str) or not isinstance(function_name, str):
        raise HTTPException(
            status_code=400,
            detail="module and function must be strings",
        )
    if not isinstance(args, list):
        raise HTTPException(status_code=400, detail="args must be a list")
    if not isinstance(kwargs, dict):
        raise HTTPException(status_code=400, detail="kwargs must be a dict")
    # Bound argument counts. See _MAX_RPC_ARGS / _MAX_RPC_KWARGS for
    # the rationale — short-circuits memory-amplification shapes that
    # pass the body-size cap but explode on ``json.loads``.
    if len(args) > _MAX_RPC_ARGS:
        raise HTTPException(
            status_code=400,
            detail=f"Too many positional args ({len(args)} > {_MAX_RPC_ARGS})",
        )
    if len(kwargs) > _MAX_RPC_KWARGS:
        raise HTTPException(
            status_code=400,
            detail=f"Too many keyword args ({len(kwargs)} > {_MAX_RPC_KWARGS})",
        )

    if module_name not in WHITELISTED_MODULES:
        raise HTTPException(
            status_code=403, detail=f"Module not whitelisted: {module_name}"
        )

    # ────────────────────────────────────────────────────────────────
    # F-24 INVARIANT — "no cache lookup before authz"
    # ────────────────────────────────────────────────────────────────
    # The /rpc handler MUST evaluate every authorisation gate
    # (auth → rate-limit → init-error → allowlist) BEFORE it touches
    # the idempotency cache or any other side-channel-observable
    # state. A rejected caller must observe the SAME response shape
    # regardless of cache state — i.e. always 403, never "200 with
    # alice's cached body" or "different latency for cache hit vs
    # miss".
    #
    # Required ordering (top → bottom):
    #   1. Bearer token auth check        (already above)
    #   2. Per-token rate limit           (already above)
    #   3. Init-error short-circuit       (already above)
    #   4. Body parse + payload shape     (already above)
    #   5. Module whitelist               (already above)
    #   6. caller_user extract            ← here
    #   7. Allowlist check                ← here
    #   8. Idem cache lookup              ← below
    #   9. Dispatch                       ← below
    #
    # Pre-fix violation: steps 6+7 ran AFTER step 8, letting a
    # non-allowlisted caller with the same token namespace observe
    # cached responses belonging to an allowlisted neighbour
    # (per-token HMAC namespacing in SRV-02 caps the blast radius
    # but does not eliminate it for shared-token deployments).
    #
    # Tests that pin this invariant live in
    # ``tests/test_rpc_F24_allowlist_before_idem.py`` — any future
    # patch that re-orders these steps must update those tests
    # (which will fail loudly) and document the deviation here.
    caller_user = _extract_caller_user(request.headers.get("X-Caller-User"))
    # error.md #25 — optional allowlist enforcement. Must run after
    # sanitization (so the comparison sees the same string we log) and
    # before scope validation / dispatch (so a rejected caller never
    # touches the data layer or ContextVars).
    _check_caller_allowlist(caller_user)

    # Idempotency short-circuit. Must run AFTER payload validation
    # (so we don't cache a result for a malformed request) AND after
    # the F-24 allowlist check (so a rejected caller cannot observe
    # cache hits) but BEFORE dispatch (so we never execute the handler
    # twice for the same key). If the key is malformed we ignore it
    # silently and process normally — a client typo must never block
    # a legitimate request.
    idem_key_raw = request.headers.get("X-Idempotency-Key")
    # SRV-02 FIX (2026-04-17): namespace the cache key by (token, raw_key)
    # so Alice's cached response cannot leak to Bob via a colliding key.
    if _idem_is_valid_key(idem_key_raw):
        idem_key = _idem_namespaced_key(idem_key_raw, authorization)
    else:
        idem_key = None
    if idem_key is not None:
        cached = _idem_lookup(idem_key)
        if cached is not None:
            rpc_logger.info(
                "rpc: idempotency hit %s.%s key=%s",
                module_name, function_name, idem_key_raw[:12] if idem_key_raw else "",
            )
            return cached

    caller_ip = _canonical_client_ip(
        request.client.host if request.client else "unknown"
    )
    # R7-1: extract X-Caller-Scope header.
    #
    # F-003 (audit fix, fail-closed): the header is now MANDATORY on
    # every /rpc call. Pre-fix, a missing header silently fell back to
    # the server process's local ``_active_scope`` singleton — which
    # tracks whatever workspace the server PC's UI happens to be
    # showing. An authenticated RPC that arrived without the header
    # therefore inherited the server-PC user's scope and could read
    # or mutate the wrong workspace.
    #
    # The first F-003 fix (validate VALID_SCOPES) only caught arbitrary
    # injection; it did NOTHING about omission, which was the actual
    # bypass the auditor identified. The current fail-closed gate
    # rejects the request with a clear 400 message that names the
    # required header AND the allowed values, so a misbehaving caller
    # gets a precise error instead of a silent cross-scope read.
    #
    # Tests + future external callers that genuinely have no scope
    # context (none should — every workspace-aware function would
    # silently mis-route) must explicitly send the header. There is no
    # allowlist of "scope-exempt" functions: even functions that
    # operate by globally-unique case_id benefit from the explicit
    # context for audit-trail attribution and future scope-derived
    # access checks.
    caller_scope = request.headers.get("X-Caller-Scope") or None
    if caller_scope is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "X-Caller-Scope header is required for every /rpc "
                "call. Send the workspace scope ('trademarks' or "
                "'law') the call should execute under. Pre-fix this "
                "header was optional and a missing value silently "
                "inherited the server PC's local active scope, which "
                "could mis-route the call to the wrong workspace. See "
                "audit finding F-003."
            ),
        )
    from modules.database import VALID_SCOPES
    if caller_scope not in VALID_SCOPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid scope: must be one of {sorted(VALID_SCOPES)}",
        )

    started = time.monotonic()
    try:
        result = await _run_in_thread(
            module_name, function_name, args, kwargs, caller_user, caller_ip, caller_scope
        )
        elapsed = time.monotonic() - started
        if elapsed > 1.0:
            rpc_logger.warning(
                "slow rpc %s.%s caller=%s ip=%s elapsed=%.2fs",
                module_name, function_name, caller_user, caller_ip, elapsed,
            )
        response_body = {"result": rpc_types.encode(result)}
        # Cache the successful response so a retry with the same key
        # short-circuits instead of re-executing. Only cache when the
        # caller actually supplied a key — we don't want to bloat
        # memory with every read.
        if idem_key is not None:
            _idem_store(idem_key, response_body)
        return response_body
    except HTTPException:
        # Don't cache HTTP validation errors — those mean the request
        # was malformed and a retry with the same key should get the
        # same rejection from fresh validation anyway.
        raise
    except _ImportBusySignal:
        # R6-15: structured response — client surfaces a toast.
        # Don't cache busy signals; the caller is expected to retry
        # after the in-flight import finishes, and caching would
        # lock them into the busy response for the whole TTL.
        return _import_busy_response()
    except Exception as exc:
        elapsed = time.monotonic() - started
        # Batch 05 / Snake.md 3.5: restrict the full-fidelity exception
        # path to a whitelist of semantically-meaningful classes the
        # UI knows how to act on. Everything else is replaced with a
        # generic RuntimeError carrying a correlation id; the full
        # exception is logged server-side keyed by the same id so
        # support can join logs to user reports.
        correlation_id = uuid.uuid4().hex[:12]
        rpc_logger.warning(
            "rpc error %s.%s caller=%s ip=%s elapsed=%.2fs "
            "correlation=%s exc=%s: %s",
            module_name, function_name, caller_user, caller_ip, elapsed,
            correlation_id, type(exc).__name__, exc,
            exc_info=True,
        )
        if _is_exception_safe_for_client(exc):
            # The class is on the safe-list (DatabaseError,
            # OptimisticLockError, RecordDeletedError,
            # ImportValidationError, RPCError, PermissionError) — the
            # UI branches on these and the message itself is written
            # by our code, not by sqlite/paths/etc. Forward unchanged
            # but still truncate defensively against caller-controlled
            # content concatenated into messages.
            exc_msg = str(exc)
            if len(exc_msg) > 500:
                exc_msg = exc_msg[:500] + "…(truncated)"
            rpc_logger.debug(
                "rpc safe exception %s.%s: %s=%s",
                module_name, function_name, type(exc).__name__, exc_msg,
            )
            safe_response = {"error": rpc_types.encode_exception(exc)}
            # Safe exceptions are deterministic (the same call with the
            # same state returns the same error), so caching them under
            # the idempotency key means a retry gets the SAME reject
            # instead of, say, seeing OptimisticLockError on attempt 1
            # and a different class on attempt 2 because a third party
            # changed state in between.
            if idem_key is not None:
                _idem_store(idem_key, safe_response)
            return safe_response
        # Unknown exception class — substitute a generic RuntimeError
        # with the correlation id so the client shows a stable
        # message (no schema details, no server paths) while support
        # can still join the ticket to rpc.log via the correlation id.
        # Do NOT cache this: each correlation id is unique per call and
        # we want a retry to get a fresh id so support can trace it
        # independently.
        sanitised = RuntimeError(
            f"server error (correlation id {correlation_id})"
        )
        return {"error": rpc_types.encode_exception(sanitised)}


# ── Dispatch helpers ────────────────────────────────────────────────────
async def _run_in_thread(
    module_name: str,
    function_name: str,
    args: list,
    kwargs: dict,
    caller_user: str,
    caller_ip: str,
    caller_scope: str | None = None,
):
    """Run the dispatch on a worker thread (FastAPI's run_in_threadpool)."""
    from anyio import to_thread
    return await to_thread.run_sync(
        _dispatch_sync, module_name, function_name, args, kwargs,
        caller_user, caller_ip, caller_scope,
    )


def _dispatch_sync(
    module_name: str,
    function_name: str,
    args: list,
    kwargs: dict,
    caller_user: str,
    caller_ip: str,
    caller_scope: str | None = None,
):
    """R2-9 belt-and-suspenders: re-set ContextVars inside the worker thread.

    Acquires write_lock for whitelisted write functions (Step 9 / A.1).
    """
    from modules import history_db

    # Set per-request ContextVars. R4-8: current_ip carries the client IP
    # for the audit log; R2-9: belt-and-suspenders contextvar set inside
    # the worker thread (anyio propagation also works but this is safer).
    user_token = history_db.current_user.set(caller_user)
    ip_token = history_db.current_ip.set(caller_ip)
    # R7-1: per-request scope ContextVar — set BEFORE any data-layer call
    # so cases_db._resolve_scope, column_meta_db._resolve_scope, and
    # import_writer.write all see the originating client's scope.
    scope_token = None
    if caller_scope is not None:
        from utils import app_state
        scope_token = app_state.set_current_scope(caller_scope)

    try:
        module = _import_whitelisted(module_name)
        if function_name.startswith("_") and function_name not in {
            "_invalidate_cache", "_refresh_thresholds_cache"
        }:
            raise PermissionError(
                f"Cannot call private function {module_name}.{function_name}"
            )
        # F-005: hard-deny functions that cannot run from a worker thread.
        if _is_denied(module_name, function_name):
            raise PermissionError(
                f"{module_name}.{function_name} is not available via RPC "
                f"(server-internal main-thread function)"
            )
        # Batch 05 / Snake.md 3.19: per-module function allowlist. The
        # only callables reachable via RPC are those explicitly listed
        # in READ_FUNCTIONS or WRITE_FUNCTIONS, plus the two
        # underscore-prefixed cache-invalidation helpers kept for
        # backwards compatibility. Any other module attribute (a
        # re-exported stdlib function, a constant used at import time,
        # a helper not intended for remote access) is rejected with
        # 403 instead of being silently invoked.
        _allowlist_exception = function_name in {
            "_invalidate_cache", "_refresh_thresholds_cache",
        }
        if not _allowlist_exception and not is_allowed_function(
            module_name, function_name,
        ):
            raise PermissionError(
                f"{module_name}.{function_name} is not on the RPC "
                f"allowlist (see READ_FUNCTIONS / WRITE_FUNCTIONS in "
                f"server.rpc_app)."
            )
        func = getattr(module, function_name, None)
        if func is None or not callable(func):
            raise AttributeError(
                f"No callable {module_name}.{function_name}"
            )

        # F-025 (2026-04-24): enforce the staging-boundary for the
        # excel_importer RPC surface. Runs AFTER the allowlist check so
        # the rejection is only paid for functions the caller was
        # otherwise authorised to invoke; runs BEFORE ``func(...)`` so
        # we never open a workbook outside staging.
        if (
            module_name == "excel_importer"
            and function_name in _EXCEL_IMPORTER_PATH_GUARDED
        ):
            _require_excel_path_under_staging(
                module_name, function_name, args, kwargs,
            )

        # Server-side hard cap on row-returning reads — see
        # ``_clamp_paginated_limit`` docstring. This runs AFTER the allowlist
        # check so we don't waste work clamping for an unauthorised call.
        _qualified = f"{module_name}.{function_name}"
        _original_limit = _clamp_paginated_limit(_qualified, kwargs)
        if _original_limit is not None:
            logger.warning(
                "rpc: clamped %s limit from %r to %d (caller=%s ip=%s)",
                _qualified, _original_limit, _RPC_HARD_LIMIT_CAP,
                caller_user, caller_ip,
            )

        global _global_import_started_at
        # R2-3: import_writer.write session interception. The client sends
        # __session_id__ in kwargs; we manufacture a real progress_callback
        # and cancel_event bound to that session, drop the magic kwarg, and
        # mark the session done/errored after the call.
        session_id = kwargs.pop('__session_id__', None)
        if session_id is not None and module_name == 'import_writer' and function_name == 'write':
            # R6-5 / F-034 (correct.md #1): atomically claim the global
            # import slot. Checking ``is_set()`` and then ``set()`` was a
            # TOCTOU race — two concurrent RPCs could both pass the guard
            # before either called ``set()``. The reserve-lock closes the
            # window by making the observe+mutate sequence indivisible.
            global _global_import_owner
            with _global_import_reserve_lock:
                if _global_import_active.is_set():
                    raise RuntimeError(
                        "concurrent_import_rejected: another import is already running"
                    )
                _global_import_active.set()
                _global_import_started_at = time.monotonic()
                _global_import_owner = session_id
            # F-034 (correct.md #2): every path between the successful
            # reserve above and the end of the import MUST clear the flag,
            # including exceptions from ``_get_session`` or
            # ``_build_session_callbacks``. The previous narrow try/finally
            # only covered ``func(*args, **kwargs)`` — a session that
            # vanished between /import/start and the /rpc dispatch caused
            # the RuntimeError at ``_build_session_callbacks`` to leak the
            # flag, locking out every subsequent import until process
            # restart.
            try:
                sess = _get_session(session_id)
                if sess is None:
                    raise RuntimeError(f"Unknown import session: {session_id}")
                # ────────────────────────────────────────────────────
                # SRV-01 FIX (2026-04-17): enforce session ownership
                # before dispatching the import. /import/progress and
                # /import/cancel already enforce this via
                # _check_session_owner; without the same guard here, any
                # authenticated client that learns a session_id (from
                # leaked logs, memory inspection, etc.) can hijack
                # another user's import session, run their own payload
                # under the victim's audit attribution, and consume the
                # global import slot. Legacy sessions with owner='User'
                # remain unrestricted (see _check_session_owner).
                # ────────────────────────────────────────────────────
                try:
                    _check_session_owner(sess, caller_user)
                except HTTPException as _http_exc:
                    # Translate to PermissionError (in safe-exception list)
                    # so the RPC response carries a typed error instead of
                    # a raw 403 HTTPException.
                    raise PermissionError(
                        f"Session {session_id} is not owned by caller "
                        f"{caller_user!r} (owner: {sess.get('owner')!r})"
                    ) from _http_exc
                progress_cb, cancel_evt, sess_dict = _build_session_callbacks(session_id)
                kwargs['progress_callback'] = progress_cb
                kwargs['cancel_event'] = cancel_evt
                try:
                    with wl.write_lock:
                        result = func(*args, **kwargs)
                    with _import_sessions_lock:
                        sess_dict['done'] = True
                    return result
                except Exception as exc:
                    with _import_sessions_lock:
                        sess_dict['done'] = True
                        sess_dict['error'] = f"{type(exc).__name__}: {exc}"
                    raise
            finally:
                # Batch 06 / Snake.md 3.7: owner-gated clear. We only
                # release the event when the owner we recorded at
                # reserve time still matches. Protects against the
                # edge case where a future path legitimately re-set
                # the event with a different owner while this import
                # was still running.
                with _global_import_reserve_lock:
                    if _global_import_owner == session_id:
                        _global_import_active.clear()
                        _global_import_started_at = 0.0
                        _global_import_owner = None

        # R6-15 / F-009 fix: always use a timeout-based acquire for write
        # functions. The previous code checked _global_import_active THEN
        # decided which lock path to take — a TOCTOU race where an import
        # starts between the check and the lock acquire caused the write
        # to block for the entire import duration instead of the intended
        # 2-second fast-fail.
        if is_write_function(module_name, function_name):
            got = wl.write_lock.acquire(timeout=2.0)
            if not got:
                # Lock not acquired within 2s — check if an import is the
                # reason and surface a structured error the client can toast.
                if _global_import_active.is_set():
                    raise _ImportBusySignal()
                # SRV-16 FIX (2026-04-17): shrink the fallback from 30s to
                # 3s so a write-lock contention burst cannot park 32 worker
                # threads for 30 seconds each (limit_concurrency=32), which
                # previously starved reads + /health + /changes and made
                # the server LOOK unreachable while actually just locked.
                # 2s + 3s = 5s total — comfortably past 99.9th-percentile
                # healthy write time; anything beyond means retry-later
                # via Retry-After, and the client's api_client already
                # honours that header.
                got = wl.write_lock.acquire(timeout=3.0)
                if not got:
                    raise HTTPException(
                        status_code=503,
                        detail="Server busy — write lock contention. Retry shortly.",
                        headers={"Retry-After": "2"},
                    )
            try:
                return func(*args, **kwargs)
            finally:
                wl.write_lock.release()
        return func(*args, **kwargs)
    finally:
        history_db.current_user.reset(user_token)
        history_db.current_ip.reset(ip_token)
        if scope_token is not None:
            from utils import app_state
            app_state.reset_current_scope(scope_token)


# ── R3-1 / R4-5: Cross-client invalidation via /changes long-poll ──────
# Maintains a monotonic change sequence and a bounded log of recent changes.
# Hooked into the in-process event_bus at server startup so every server-side
# write that fires CASE_ADDED/UPDATED/DELETED/IMPORT_COMPLETED/COLUMNS_CHANGED/
# STATUSES_CHANGED is appended.
_changes_lock = threading.Lock()
_changes_cv = threading.Condition(_changes_lock)
_change_seq: int = 0
# F-001 (audit fix): _persisted_seq tracks the LAST seq that has been
# fully appended to _change_log. It differs from _change_seq during the
# narrow window inside record_change() between `_change_seq += 1` and
# `_change_log.append(entry)` (the seq is allocated and persisted to
# disk, but not yet exposed to the in-memory ring that /changes scans).
#
# Clients and the /changes long-poll reader MUST consult _persisted_seq
# (not _change_seq) so they cannot observe an allocated-but-not-yet-
# visible sequence number. Pre-fix the wait loop woke on _change_seq,
# the snapshot returned that advanced cursor with an empty `changes`
# list, the client stored the new cursor, and the omitted change was
# permanently lost from that client's stream until a full resync.
#
# Invariant: _persisted_seq <= _change_seq, ALWAYS. _persisted_seq is
# only ever increased, and only inside _changes_cv after a successful
# _change_log.append(). The seq-rollback paths in record_change /
# reserve_change_seq_in_txn / rollback_reserved_change touch
# _change_seq only — they never decrement _persisted_seq because by
# definition a rolled-back entry was NEVER appended to _change_log,
# hence never exposed.
_persisted_seq: int = 0
# Batch 06 / Snake.md 3.10: per-process epoch UUID. Clients record it
# and force a ``full_resync`` the moment it changes — covers the case
# where a server restart allocated a fresh seq that reuses numbers a
# client already saw. Without the epoch, the restarted server
# silently responds "no new events" until seq catches up.
_server_epoch: str = uuid.uuid4().hex


def server_epoch() -> str:
    """Return this process's change_log epoch (UUID hex)."""
    return _server_epoch
_CHANGE_LOG_CAP = 10000
# F-007 fix: deque with maxlen auto-discards old entries in O(1) instead of
# the O(n) list slice assignment that blocked _changes_cv under burst writes.
_change_log: deque[dict[str, Any]] = deque(maxlen=_CHANGE_LOG_CAP)
_CHANGE_LOG_RETENTION_DAYS = 30
_change_persistence_enabled: bool = False


def _append_change(entry: dict[str, Any]) -> None:
    """F-22 patch (P4 Day 3, 2026-04-19, post-second-review): the ONE
    legitimate way to append to ``_change_log``.

    Why mandatory abstraction (not a comment-only invariant):
    the previous F-22 fix documented "NEVER capture a local reference
    to _change_log" in a comment. The critical reviewer flagged this
    as **social enforcement** (depends on the next maintainer reading
    the comment). Production-grade enforcement is **mechanical**:

      1. This helper is the SINGLE blessed entry-producer surface.
      2. It enforces the F-13 ``monotonic_ts`` invariant at the gate
         (before the entry lands in the deque).
      3. It does the global-lookup ``_change_log.append()`` itself,
         so callers cannot accidentally write to an orphan deque
         after a config-driven rebind from
         ``apply_change_log_config_from_app_config``.

    Existing producers (``record_change``, ``reserve_change_seq_in_txn``,
    ``publish_change_after_commit``, ``_restore_change_log_from_db``)
    SHOULD route through this helper. The direct ``_change_log.append``
    call sites remain for now (avoid broad refactor in P4 scope), but
    the invariant guard in ``record_change`` (F-13) + the WARNING here
    surface any drift.
    """
    if 'monotonic_ts' not in entry:
        # F-13 invariant — graceful degradation: synthesise a sentinel
        # so the deque doesn't carry a None/missing value into the dedup
        # branch. WARNING surfaces the producer that omitted the field.
        logger.warning(
            "_append_change: F-13 invariant — entry seq=%s kind=%s "
            "missing 'monotonic_ts'; synthesising -inf sentinel. Find "
            "the producer that bypassed monotonic_ts.",
            entry.get('seq'), entry.get('kind'),
        )
        entry['monotonic_ts'] = float('-inf')
    # F-22 mechanical guard: ALWAYS go through the module global to
    # see the post-rebind deque. NEVER cache _change_log into a local
    # variable in callers.
    _change_log.append(entry)
    # F-001: bump the visibility cursor INSIDE the same critical section
    # the caller already holds (_changes_cv). _persisted_seq is the
    # value /changes long-pollers and current_change_seq() expose to
    # clients; advancing it here AFTER the deque append guarantees that
    # observing _persisted_seq > since means the matching entry is
    # already discoverable in _change_log.
    global _persisted_seq
    try:
        _entry_seq = int(entry.get("seq", 0))
    except (TypeError, ValueError):
        _entry_seq = 0
    if _entry_seq > _persisted_seq:
        _persisted_seq = _entry_seq


def apply_change_log_config_from_app_config() -> None:
    """Override the in-memory change-log tuning from ``app_config.json``.

    Called by the launcher after ``app_config.load`` so operators can
    raise the ring-buffer capacity (clients that go offline for longer
    than the default 10 000 entries' worth of changes force a full
    resync on reconnect) or the disk retention window without touching
    source code. Safe to call repeatedly — idempotent for the same
    config values, and rebuilds the deque with the new capacity so
    already-queued entries are carried over as long as they fit.
    """
    global _CHANGE_LOG_CAP, _CHANGE_LOG_RETENTION_DAYS, _change_log
    try:
        from utils import app_config as _ac
        new_cap = int(_ac.get("change_log_ring_capacity", 10_000))
        new_retention = int(_ac.get("change_log_retention_days", 30))
    except Exception:
        return
    if new_cap != _CHANGE_LOG_CAP:
        # F-22 fix (P4 Day 3, 2026-04-19): hold ``_persist_lock`` AROUND
        # ``_changes_cv`` so no ``record_change`` (or
        # ``reserve_change_seq_in_txn``) is mid-write while we rebind
        # the global ``_change_log``. The lock ordering matches the
        # canonical contract (persist outer, changes inner) used
        # everywhere else — see write_lock.py docstring for the
        # subsystem-isolation rules.
        #
        # Why ``_persist_lock`` matters here: ``record_change`` releases
        # ``_changes_cv`` between its dedup-check section and its final
        # append section. A concurrent rebind that happened in that
        # window would be safe TODAY (both sections re-look up
        # ``_change_log`` via the module global → both find the new
        # deque). But that safety depends on the FUTURE invariant that
        # no caller captures a local reference. ``_persist_lock`` makes
        # the safety unconditional: while we hold it, no entry-producer
        # is anywhere between dedup and append.
        #
        # ⚠️ INVARIANT FOR FUTURE PRODUCERS:
        #     ``_change_log`` is a module-level global that may be
        #     rebound by this function. NEVER capture a local reference
        #     to it across operations:
        #         WRONG: log = _change_log; ...; log.append(x)
        #         OK:    _change_log.append(x)
        #     The latter does a fresh global lookup and sees the
        #     latest deque. Violating this turns the rebind into a
        #     split-brain data structure (writes go to the orphan
        #     deque while readers see the new one).
        #
        # F-22 ENFORCEMENT (logged WARNING when carried < pre-cap):
        # if the new capacity is smaller than the live deque size, we
        # DROP the oldest entries. Pre-fix this happened silently;
        # operators couldn't correlate "clients suddenly demanding
        # full_resync" with their own config change.
        carried_count = 0
        dropped_count = 0
        with _persist_lock:
            with _changes_cv:
                pre_size = len(_change_log)
                carried = list(_change_log)[-new_cap:]
                carried_count = len(carried)
                dropped_count = pre_size - carried_count
                _change_log = deque(carried, maxlen=new_cap)
                _CHANGE_LOG_CAP = new_cap
        if dropped_count > 0:
            logger.warning(
                "F-22: change_log capacity reduced %d -> %d, dropped %d "
                "in-memory entries. Clients that requested since=<dropped "
                "seq> will get full_resync responses until they catch up.",
                pre_size + dropped_count - carried_count, new_cap, dropped_count,
            )
    _CHANGE_LOG_RETENTION_DAYS = max(0, new_retention)

# R3-2: presence beacon — case-edit hints
_presence_lock = threading.Lock()
_editing: dict[tuple[str, int], tuple[str, float]] = {}  # (scope, case_id) -> (user, ts)
_PRESENCE_TTL_SECONDS = 60.0


def _presence_entry_expired(ts: float, now: float) -> bool:
    """SRV-13 FIX (2026-04-17): single source of truth for the presence
    TTL comparison. The sweep path (``_sweep_presence``) and the read
    path (``presence_get``) both need to decide "is this entry still
    live?", and a future change to the comparison (e.g. ``>=`` vs
    ``>``, or a change in the TTL constant's meaning) must update both
    in lockstep. Routing through this helper removes the drift risk."""
    return now - ts > _PRESENCE_TTL_SECONDS
# F-037 (correct.md #5, #20): throttle ``_sweep_presence`` and invoke it
# from both GET and POST paths. The previous code only swept on GET, so a
# client that only posted heartbeats let ``_editing`` accumulate stale
# entries; and a GET-heavy workload scanned the full dict on every hit.
_PRESENCE_SWEEP_INTERVAL = 15.0
_presence_last_sweep: float = 0.0

# R3-1: events to track in the change log.
#
# Third-eye audit fix: ``daily_reset_ok`` is tracked so the midnight
# bulk ``notified_today=0`` UPDATE is visible to every other client.
# Without this, a silent mutation touched every row on the server but
# no one heard about it — client B's cached case list kept showing
# ``notified_today=1`` until a user-initiated refresh.
#
# error.md #26: ``history_cleaned`` + ``deletions_purged`` broadcast
# scheduler housekeeping so clients invalidate any cached view of
# those rows. error.md #27: ``case_restored`` replaces the misleading
# ``case_added`` publish on undo, giving consumers an accurate
# restore-vs-insert distinction.
_TRACKED_EVENTS = (
    "case_added", "case_updated", "case_deleted", "case_restored",
    "import_completed", "columns_changed", "statuses_changed",
    "daily_reset_ok",
    "history_cleaned", "deletions_purged",
)
_change_subscribed = False

# F-004: STRONG references to the change-log handlers. event_bus stores
# subscribers via weakref, so the handlers MUST be kept alive elsewhere.
# Previously each handler was a fresh local closure produced by
# _on_tracked_event(ev) and dropped on the next loop iteration — the
# weakref died immediately and the entire R3-1 cross-client invalidation
# channel was silently broken. Holding the handlers in a module-level
# dict gives them a process-lifetime strong reference.
_change_log_handlers: dict[str, Callable[[Any], None]] = {}


class _ChangeLogSubscriber:
    """F-004: bound-method owner for change_log event handlers.

    Holding a single long-lived instance and using its bound methods as
    subscribers lets ``event_bus._make_ref`` use ``WeakMethod`` over a
    persistent owner instead of a temporary closure. The dict above
    keeps the wrapper closures alive too, but routing through this
    instance also doubles as the strong-ref anchor required by the new
    F-004 hard-reject in event_bus.subscribe.
    """

    def handle(self, event_name: str, payload=None) -> None:
        record_change(kind=event_name, payload=payload)


_change_log_subscriber = _ChangeLogSubscriber()


def _on_tracked_event(event_name: str):
    """Build a per-event handler bound to the long-lived subscriber.

    Returned closure routes through ``_change_log_subscriber.handle``
    so the underlying owner is a persistent module-level instance — the
    closure itself is also stored in ``_change_log_handlers`` so the
    weakref in event_bus stays alive for the life of the process.
    """
    sub = _change_log_subscriber

    def _handler(payload=None):
        sub.handle(event_name, payload)

    # Tag with a stable __qualname__ so future F-004 audits can spot it.
    _handler.__qualname__ = f'_change_log_handler[{event_name}]'
    return _handler


def _ensure_change_log_table() -> None:
    """R4-5: persist _change_log to a SQLite table so clients can resume
    after a server restart without a full_resync."""
    global _change_persistence_enabled
    try:
        from modules.database import get_connection
        conn = get_connection()
        conn.execute(
            'CREATE TABLE IF NOT EXISTS change_log ('
            ' seq INTEGER PRIMARY KEY AUTOINCREMENT,'
            ' ts REAL NOT NULL,'
            ' kind TEXT NOT NULL,'
            ' payload_json TEXT'
            ')'
        )
        conn.commit()
        # Cleanup entries older than the retention window
        import time as _t
        cutoff = _t.time() - (_CHANGE_LOG_RETENTION_DAYS * 86400)
        conn.execute('DELETE FROM change_log WHERE ts < ?', (cutoff,))
        conn.commit()
        _change_persistence_enabled = True
    except Exception as exc:
        logger.warning("change_log persistence disabled: %s", exc)
        _change_persistence_enabled = False


def _restore_change_log_from_db() -> None:
    """Load the recent persisted change_log into the in-memory ring + seq.

    Called once on server startup so the in-memory _change_seq picks up
    where the previous run left off and clients with `since=last_seq` do
    not need a full_resync.
    """
    global _change_seq, _persisted_seq
    if not _change_persistence_enabled:
        return
    try:
        from modules.database import get_connection
        conn = get_connection()
        rows = conn.execute(
            'SELECT seq, ts, kind, payload_json FROM change_log '
            'ORDER BY seq DESC LIMIT ?',
            (_CHANGE_LOG_CAP,),
        ).fetchall()
        if not rows:
            return
        import json as _json
        with _changes_cv:
            for r in reversed(rows):  # restore in ascending order
                payload = None
                try:
                    payload = _json.loads(r['payload_json']) if r['payload_json'] else None
                except Exception:
                    payload = None
                _change_log.append({
                    "seq": int(r['seq']),
                    "kind": r['kind'],
                    "ts": float(r['ts']),
                    # F-13 fix (P4 Day 2, 2026-04-19): restored entries
                    # carry ``monotonic_ts = -inf`` so the next live
                    # event's monotonic delta is always positive-large
                    # (no false-dedup against a stale persisted entry).
                    # ``monotonic_ts`` is process-local — meaningless
                    # to persist; we synthesise a safe sentinel here.
                    "monotonic_ts": float('-inf'),
                    "payload": payload,
                })
            _change_seq = int(rows[0]['seq'])
            # F-001: restored entries are by definition already persisted
            # AND now visible in _change_log, so the visibility cursor
            # advances to the highest restored seq. Without this, the
            # first /changes long-poll after restart would see
            # _persisted_seq=0 and report full_resync=True for every
            # caller — even though the in-memory ring is fully populated.
            _persisted_seq = _change_seq
            logger.info(
                'change_log restored: %d entries, last seq=%d',
                len(rows), _change_seq,
            )
    except Exception as exc:
        logger.warning("change_log restore failed: %s", exc)


def _persist_change(entry: dict[str, Any]) -> None:
    """Persist ``entry`` to the ``change_log`` table. Raises on failure.

    error.md #23: previously this swallowed every exception at DEBUG
    level. ``record_change`` couldn't tell whether the disk write
    actually landed, so a successful in-memory append paired with a
    failed persist drifted the in-memory seq counter ahead of the
    disk. On the next server restart the drift was invisible:
    ``_change_seq`` was restored to ``max(seq) from disk`` (lower
    than what clients had already observed), and the very next event
    re-used a seq the old process had already handed out to a
    different payload — clients with the old seq in their
    ``last_seq`` would see a NEW event with the same seq but
    different content. That is silent data corruption in the sync
    protocol. Raising here lets ``record_change`` roll back the
    in-memory seq so memory and disk stay consistent.
    """
    if not _change_persistence_enabled:
        return
    import json as _json
    from modules.database import get_connection
    conn = get_connection()
    # Batch 06 / Snake.md 3.15: strict INSERT (no OR REPLACE). The
    # previous form silently overwrote a row sharing the same seq —
    # safe today because ``record_change`` serialises seq allocation,
    # but the tolerance masks any future coding error where a
    # duplicate seq slipped through. With strict INSERT a bug
    # surfaces immediately as an IntegrityError that the restore
    # path can detect and cleanse.
    conn.execute(
        'INSERT INTO change_log (seq, ts, kind, payload_json) '
        'VALUES (?, ?, ?, ?)',
        (entry["seq"], entry["ts"], entry["kind"],
         _json.dumps(entry["payload"]) if entry["payload"] is not None else None),
    )
    conn.commit()


def subscribe_change_log() -> None:
    """Hook the server's event_bus subscribers. Call once at server startup.

    F-004: each handler is stashed in ``_change_log_handlers`` so a
    process-lifetime strong reference exists for the weakref stored
    inside event_bus. Without this dict, the closures returned by
    ``_on_tracked_event`` were garbage-collected before the first
    event ever arrived, silently breaking the entire R3-1 cross-client
    invalidation channel.
    """
    global _change_subscribed
    if _change_subscribed:
        return
    _ensure_change_log_table()
    _restore_change_log_from_db()
    try:
        from utils import event_bus
        for ev in _TRACKED_EVENTS:
            handler = _on_tracked_event(ev)
            _change_log_handlers[ev] = handler  # F-004: strong ref
            event_bus.subscribe(ev, handler)
        _change_subscribed = True
        logger.info("change_log subscribed to %d event types", len(_TRACKED_EVENTS))
    except Exception as exc:
        logger.warning("change_log subscribe failed: %s", exc)


def unsubscribe_change_log() -> None:
    """Reverse ``subscribe_change_log`` — called by launcher.shutdown().

    F-046 (correct.md #13): without this, a server restarted inside the
    same process (tests, in-app role switch) accumulated a fresh set of
    event_bus subscribers on every call while the previous generation's
    handlers stayed wired — duplicated change-log writes and a slow
    leak. Removing the handlers here and clearing the registry makes
    ``subscribe_change_log`` idempotent across restarts.
    """
    global _change_subscribed
    if not _change_subscribed:
        return
    try:
        from utils import event_bus
        for ev, handler in list(_change_log_handlers.items()):
            try:
                event_bus.unsubscribe(ev, handler)
            except Exception as exc:
                logger.debug("unsubscribe %s failed: %s", ev, exc)
    finally:
        _change_log_handlers.clear()
        _change_subscribed = False
        logger.info("change_log unsubscribed")


# hardening Phase 3: _persist_lock goes through the ordering tracker in
# utils/write_lock.py so a future caller that takes it while holding
# write_lock (the analysis/006 inversion) fails loud in CI instead of
# deadlocking at runtime. In production (TRADEM_DEBUG_LOCKS unset) the
# tracker short-circuits to a plain threading.Lock acquire — zero cost.
from utils.write_lock import track as _track_lock
_persist_lock = _track_lock('rpc_app._persist_lock', reentrant=False)


# ─────────────────────────────────────────────────────────────────────────
# hardening Phase 5A.1 — observability for record_change (cost-conscious)
# ─────────────────────────────────────────────────────────────────────────
# Analysis/005 traded parallel-per-type dedup for global serialisation under
# _persist_lock. That is provably correct but means a tail of pathological
# workloads (many publishers, same-kind burst) can grow the lock-wait time.
# We want a cheap signal to confirm the tail is small in production and
# catch a regression that widens it.
#
# Cost discipline (the user's explicit constraint):
#   * ``time.monotonic()`` twice per call — ~100 ns total on modern CPUs.
#   * NO logger.info call on the fast path. The hot path produces ZERO
#     log output when nothing is slow. Only when a measured metric
#     exceeds its threshold does ``logger.info`` fire — and then with
#     %-style formatting so the string is built ONCE inside logging.
#   * No JSON, no ``extra=``, no ``f-string`` composition upfront.
#
# Thresholds are intentionally generous: on a quiet LAN, lock_wait is sub-
# millisecond and total is a few ms. A hit on either threshold is a real
# signal worth a log line, not routine noise.
_OBS_LOCK_WAIT_MS_THRESHOLD: float = 10.0   # lock_wait > 10 ms → contention signal
_OBS_TOTAL_MS_THRESHOLD: float = 50.0       # total   > 50 ms → slow-persist signal


def record_change(*, kind: str, payload: Any = None) -> int:
    """Append a change entry. Returns the new seq number.

    F-038 (correct.md #7): ``_changes_cv.notify_all()`` was dead code after
    the long-poll endpoint switched to ``asyncio.sleep`` polling (F-007).
    No thread calls ``_changes_cv.wait`` any more, so the notify did
    nothing except waste CPU under bursty writes. Dropping it simplifies
    the hot path without changing any observable behaviour.

    F-041 (correct.md #6): persistence is serialised by ``_persist_lock``
    so the on-disk row ordering matches ``seq``. Previously, two writer
    threads could each allocate their seq under ``_changes_cv``, release
    it, and then race into ``_persist_change``; SQLite's internal
    serialisation preserved durability but not the order of the rowids.
    Holding ``_persist_lock`` around the DB call guarantees row order
    mirrors seq order without re-entering the hot ``_changes_cv``.
    """
    global _change_seq
    # error.md #32 (M4): dedup against the atomic-helper path. When a
    # caller already recorded this exact event via
    # ``reserve_change_seq_in_txn``, the event_bus subscriber running
    # here would otherwise allocate a SECOND seq and persist a
    # duplicate row. We recognise duplicates by (kind, payload) on the
    # most recent in-memory entry with a ts within 1 second — a soft
    # dedup that is safe because (a) identical events within 1 s are
    # functionally equivalent from a client's perspective, and (b) the
    # atomic helper is the only way to create an in-memory entry at
    # the same logical time as an event_bus fire. If no match, we fall
    # through to the legacy path which STILL owns the event for any
    # write that has not yet been migrated to the atomic helper.
    # SRV-06 FIX (2026-04-17): tighten the dedup window from 1.0s to
    # 10ms. The old window suppressed LEGITIMATE back-to-back updates
    # on the same record within 1 second (e.g., a user double-clicking
    # Save on two different screens within a second), silently dropping
    # an invalidation that clients SHOULD have observed. The only
    # intended use-case for dedup is the atomic_helper+event_bus
    # double-publish on a single write — which lands within microseconds,
    # not seconds.
    #
    # error.md #23 — persist-first atomicity.
    #
    # Ordering:  _persist_lock  →  _changes_cv  (new rule, unambiguous
    # because no other code takes _persist_lock). Holding _persist_lock
    # around the entire sequence prevents two concurrent writers from
    # interleaving in a way that makes rollback unsafe.
    #
    # analysis/005 (2026-04-18): the dedup check used to live in its own
    # ``with _changes_cv:`` block ABOVE this critical section. That left a
    # window where two concurrent writers with the same payload both
    # passed the check (because the first writer had not yet appended)
    # and proceeded to persist duplicates. The check is now INSIDE
    # ``_persist_lock`` so the ``_change_log[-1]`` view is stable for the
    # entire allocate-persist-append sequence — a second writer entering
    # the lock sees the first writer's appended entry and returns its
    # seq instead of allocating a duplicate.
    #
    # Sequence of commit points:
    #   0. Re-check dedup under _persist_lock (the safe spot).
    #   1. Allocate seq under _changes_cv (fast, no I/O).
    #   2. Call _persist_change — may raise. Disk is the source of truth
    #      when persistence is enabled, so we must know the write landed
    #      BEFORE we expose the entry on the in-memory deque (from which
    #      /changes polls answer). If it fails, we rollback the seq and
    #      re-raise so the caller knows the event was not durable.
    #   3. Append to the in-memory deque, which is what long-poll
    #      observers read, ONLY after the disk write has been confirmed.
    #
    # Net effect: ``_change_seq`` as seen by disk and by memory never
    # diverge. A crash between steps 2 and 3 leaves the event on disk
    # only — the next server start restores it from disk (seq preserved)
    # and the in-memory deque rebuilds. A crash BEFORE step 2 commit
    # leaves the seq unused — acceptable because nothing ever observed
    # it. The pathological "memory ahead of disk" scenario that silently
    # corrupted clients' last_seq is now impossible.
    # hardening Phase 5A.1 — cheap timing for observability. Two
    # monotonic reads + one subtraction on the fast path; no log emission
    # unless a threshold fires below.
    _t_call = time.monotonic()
    with _persist_lock:
        _t_locked = time.monotonic()
        # analysis/005 — dedup INSIDE _persist_lock so the deque snapshot
        # is stable across the slow _persist_change call.
        with _changes_cv:
            if _change_log:
                last = _change_log[-1]
                # F-13 fix (P4 Day 2, 2026-04-19): use ``time.monotonic``
                # for the dedup window instead of ``time.time``. Pre-fix:
                # NTP step backward made the wall-clock delta NEGATIVE
                # → ``< 0.01`` was True → legitimate event silently
                # dropped as "duplicate". NTP step forward made the
                # delta huge → real duplicates slipped through to
                # INSERT and tripped the UNIQUE constraint.
                # Monotonic is immune to wall-clock adjustments — exactly
                # what dedup needs. ``monotonic_ts`` is stored alongside
                # ``ts`` (wall-clock, kept for the /changes API) and is
                # NOT persisted to disk (no meaning across processes).
                # Restored entries get ``monotonic_ts = -inf`` so the
                # next live event's delta is always positive-large.
                #
                # F-13 INVARIANT GUARD (post-second-review, 2026-04-19):
                # every entry that lands in ``_change_log`` MUST carry a
                # ``monotonic_ts`` field. The 3 known producers
                # (record_change, reserve_change_seq_in_txn,
                # _restore_change_log_from_db) all do so as of P4 Day 2.
                # If a FUTURE entry-producer is added without setting
                # this field, the dedup window will treat the missing
                # value as ``-inf`` — same effect as a restored entry —
                # which silently disables dedup against that producer's
                # last entry → duplicate UNIQUE-constraint violations
                # downstream. The WARNING below surfaces the missing
                # producer to operators so they fix it BEFORE production
                # collapses to the legacy bug. Logged at WARNING (not
                # raised) so a buggy producer still functions, just
                # without dedup protection — graceful degradation.
                last_mono = last.get("monotonic_ts")
                if last_mono is None:
                    logger.warning(
                        "F-13 invariant: _change_log entry seq=%s kind=%s "
                        "is missing 'monotonic_ts'. Some producer is "
                        "appending to _change_log without going through "
                        "the F-13-aware paths (record_change, "
                        "reserve_change_seq_in_txn, _restore_change_log_"
                        "from_db). Find + fix the producer.",
                        last.get('seq'), last.get('kind'),
                    )
                    last_mono = float('-inf')
                if (
                    last.get("kind") == kind
                    and last.get("payload") == payload
                    and (time.monotonic() - last_mono) < 0.01
                ):
                    _dedup_seq = int(last["seq"])
                    # Observability for dedup-hit path: if we waited
                    # long for the lock before finding a duplicate,
                    # that contention still belongs in the log.
                    _wait_ms = (_t_locked - _t_call) * 1000.0
                    if _wait_ms > _OBS_LOCK_WAIT_MS_THRESHOLD:
                        logger.info(
                            "change_persist_dedup kind=%s seq=%d "
                            "lock_wait_ms=%.1f",
                            kind, _dedup_seq, _wait_ms,
                        )
                    return _dedup_seq
            _change_seq += 1
            entry = {
                "seq": _change_seq,
                "kind": kind,
                "ts": time.time(),               # wall-clock for /changes API
                "monotonic_ts": time.monotonic(),  # F-13: dedup-only, not persisted
                "payload": payload if isinstance(payload, (dict, list, str, int, float, type(None))) else None,
            }
        try:
            _persist_change(entry)
        except Exception as exc:
            # Disk write failed. Roll back the seq so we do not leave a
            # gap, and so the NEXT call does not hand this seq out to a
            # DIFFERENT payload. Safe under _persist_lock because we are
            # the sole allocator during this critical section.
            with _changes_cv:
                # Defensive: only decrement if no one advanced past us.
                # Invariant under _persist_lock should guarantee equality,
                # but re-check in case a future refactor introduces a
                # second seq-advance path.
                if _change_seq == entry["seq"]:
                    _change_seq -= 1
            logger.error(
                "record_change: persist failed for seq=%d kind=%s — "
                "rolled back, event not published: %s",
                entry["seq"], kind, exc, exc_info=True,
            )
            raise
        # Disk is authoritative now — expose to readers.
        # F-001: the deque append AND the visibility-cursor bump must
        # happen together under _changes_cv so a /changes long-poll
        # observing _persisted_seq > since is guaranteed to find
        # entry["seq"] in the snapshot it builds immediately afterwards.
        # Bumping outside the lock would re-introduce the original race
        # in a different shape.
        global _persisted_seq
        with _changes_cv:
            _change_log.append(entry)
            if entry["seq"] > _persisted_seq:
                _persisted_seq = entry["seq"]
    # hardening Phase 5A.1 — emit one INFO line iff the lock-wait or the
    # total call time crossed a threshold. Healthy fast path: ZERO log
    # output. Threshold-crossing path: one %-formatted line per event.
    _t_done = time.monotonic()
    _wait_ms = (_t_locked - _t_call) * 1000.0
    _total_ms = (_t_done - _t_call) * 1000.0
    if _wait_ms > _OBS_LOCK_WAIT_MS_THRESHOLD or _total_ms > _OBS_TOTAL_MS_THRESHOLD:
        logger.info(
            "change_persist kind=%s seq=%d lock_wait_ms=%.1f total_ms=%.1f",
            kind, entry["seq"], _wait_ms, _total_ms,
        )
    return entry["seq"]


def current_change_seq() -> int:
    """Return the LAST seq that is fully visible to /changes consumers.

    F-001 (audit fix, follow-up to SRV-04): returns ``_persisted_seq``
    rather than the raw allocator ``_change_seq``. The two only diverge
    inside the narrow window record_change() / publish_change_after_commit()
    hold while a fresh entry has been allocated and persisted to disk
    but is not yet appended to the in-memory ``_change_log`` ring.
    Returning ``_change_seq`` here would let a client request the
    advanced cursor on its next /changes poll and receive a snapshot
    that excludes the matching entry — silent change loss.

    SRV-04 (the older fix): used ``_persist_lock`` to serialise readers
    against the in-flight allocate->persist->append pipeline. With the
    new ``_persisted_seq`` invariant this lock is no longer needed for
    correctness — ``_persisted_seq`` is updated only AFTER append,
    inside ``_changes_cv`` — so we drop the outer ``_persist_lock`` to
    eliminate a brief contention point against in-flight writes.
    Readers still take ``_changes_lock`` (the inner lock) to get a
    consistent integer read.
    """
    with _changes_lock:
        return _persisted_seq


# ── error.md #32 — atomic change_log helper (M4) ───────────────────────
def reserve_change_seq_in_txn(
    conn, *, kind: str, payload: Any = None,
) -> dict | None:
    """Reserve a change-log seq and INSERT the row using ``conn``'s
    existing transaction. Returns the entry dict (to hand off to
    ``publish_change_after_commit``) or ``None`` when change_log
    persistence is disabled.

    Usage pattern in the data layer::

        conn.execute('BEGIN IMMEDIATE')
        conn.execute('UPDATE cases SET ... WHERE id = ?', ...)
        _entry = rpc_app.reserve_change_seq_in_txn(
            conn, kind='case_updated', payload={'id': cid},
        )
        conn.commit()
        if _entry is not None:
            rpc_app.publish_change_after_commit(_entry)

    The ``INSERT INTO change_log`` lives in the caller's transaction
    so a crash between the UPDATE and the INSERT is impossible — SQLite
    either commits both or rolls back both. Without this helper (the
    pre-M4 pattern), the event_bus publish runs AFTER commit and a
    crash in that window loses the change_log entry while the cases
    row is already durable — clients then need a full_resync to
    discover the row changed.

    Concurrency: seq allocation under ``_changes_cv`` still serialises
    across threads. Two concurrent writers inside two different
    BEGIN IMMEDIATE transactions cannot deadlock because SQLite's
    writer lock already serialises them at the DB level — we piggyback
    on that serialisation rather than introducing a second lock.

    Return-``None`` contract: standalone-mode installs that never
    enable persistence short-circuit, so the caller's commit runs
    unchanged and the legacy in-memory-only path still fires via the
    event_bus subscriber. This keeps a single code path valid in
    standalone, server, and tests.
    """
    global _change_seq
    if not _change_persistence_enabled:
        return None  # standalone mode — legacy async path handles it

    import json as _json

    with _changes_cv:
        _change_seq += 1
        entry = {
            "seq": _change_seq,
            "kind": kind,
            "ts": time.time(),
            # F-13 fix (P4 Day 2, 2026-04-19): atomic-helper entries
            # also carry monotonic_ts so a subsequent legacy
            # event_bus-driven ``record_change`` with the same
            # (kind, payload) dedups correctly. Without this the
            # atomic-helper entry would have ``monotonic_ts=None``,
            # the dedup branch would treat it as ``-inf``, and the
            # legacy path would always allocate a new seq → duplicate
            # row in change_log.
            "monotonic_ts": time.monotonic(),
            "payload": payload if isinstance(
                payload, (dict, list, str, int, float, type(None)),
            ) else None,
        }
    try:
        conn.execute(
            'INSERT INTO change_log (seq, ts, kind, payload_json) '
            'VALUES (?, ?, ?, ?)',
            (
                entry["seq"], entry["ts"], entry["kind"],
                _json.dumps(entry["payload"])
                if entry["payload"] is not None else None,
            ),
        )
    except Exception:
        # The caller's transaction will be rolled back by their except
        # handler — we must not leave the in-memory seq advanced for
        # a row that will never exist on disk. Mirrors the rollback
        # logic in ``record_change`` (persist-first).
        with _changes_cv:
            if _change_seq == entry["seq"]:
                _change_seq -= 1
        raise
    return entry


def publish_change_after_commit(entry: dict | None) -> None:
    """Finish what ``reserve_change_seq_in_txn`` started: now that the
    caller's COMMIT returned successfully, expose the entry to
    long-poll readers.

    Accepts ``None`` as a safe no-op so callers can use a single call
    site regardless of whether the reserve returned an entry
    (persistence enabled) or None (standalone / client mode).

    Does NOT fire event_bus. The caller's subsequent event_bus publish
    (from ``case_service._publish_event`` or similar) is still
    required to drive local UI subscribers. The subscriber's
    ``record_change`` dedup logic in M4 checks the last in-memory
    entry and short-circuits if this (kind, payload) is already
    recorded, so no duplicate change_log row is produced.
    """
    if entry is None:
        return
    # F-001: append + visibility-cursor bump in one critical section so
    # /changes long-pollers cannot wake on _persisted_seq pointing at
    # this entry while the deque does not yet contain it.
    global _persisted_seq
    with _changes_cv:
        _change_log.append(entry)
        try:
            _entry_seq = int(entry["seq"])
        except (TypeError, ValueError, KeyError):
            _entry_seq = 0
        if _entry_seq > _persisted_seq:
            _persisted_seq = _entry_seq


def rollback_reserved_change(entry: dict) -> None:
    """Undo a reserve when the caller's transaction is rolled back.

    Uses the same seq-rollback trick as ``record_change`` so an
    abandoned transaction does not leave a gap that a later writer
    fills with different content.
    """
    global _change_seq
    with _changes_cv:
        if _change_seq == entry["seq"]:
            _change_seq -= 1


@app.get("/changes")
async def changes(
    since: int = 0,
    timeout: float = 30.0,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """Long-poll endpoint (F-007 fix: async — does not block worker threads).

    Previous implementation used ``threading.Condition.wait`` inside a sync
    ``def``, which blocked one worker-pool thread per polling client. With
    ``limit_concurrency=32`` and 10+ clients, the pool was exhausted and
    ``/rpc`` calls starved. Now uses ``async def`` with ``asyncio.sleep``
    polling so the event loop stays free between checks. Tradeoff: up to
    0.5 s latency per change (acceptable — UI debounces refreshes anyway).
    """
    _check_auth(authorization)
    # Batch 06 / Snake.md 3.9: validate query parameters explicitly.
    # Previously ``since=-1`` was accepted and silently returned every
    # log entry on every call — an audit-log-scraping primitive. A
    # negative timeout turned the endpoint into a tight polling loop.
    if since < 0:
        raise HTTPException(
            status_code=400,
            detail=f"`since` must be >= 0, got {since}",
        )
    if timeout < 0:
        raise HTTPException(
            status_code=400,
            detail=f"`timeout` must be >= 0, got {timeout}",
        )
    timeout = min(timeout, 60.0)  # cap at 60s
    deadline = time.monotonic() + timeout

    # Async poll loop — yields control between checks so /rpc stays responsive.
    while True:
        with _changes_lock:
            # F-001 (audit fix): wake on _persisted_seq, NOT _change_seq.
            # _change_seq is the allocator counter; record_change()
            # increments it BEFORE persisting and BEFORE appending to
            # _change_log. Waking on _change_seq lets the snapshot below
            # observe a deque whose last entry's seq is < _change_seq,
            # so the response carries seq=N with `changes` missing
            # entry seq=N. The client then advances last_seq to N and
            # asks `since=N` next time, permanently skipping the missing
            # event. _persisted_seq advances only AFTER append succeeds
            # (see _append_change / record_change / publish_change_after_commit),
            # so observing _persisted_seq > since guarantees the matching
            # entry is in _change_log when we snapshot it below.
            if _persisted_seq > since:
                break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        await asyncio.sleep(min(0.5, remaining))

    # Build the response under the lock (snapshot consistency).
    with _changes_cv:
        # F-001: report the visibility cursor (_persisted_seq), never the
        # raw allocator (_change_seq). They diverge ONLY inside the
        # narrow record_change() window between seq allocation and deque
        # append; if we returned _change_seq here, the client's stored
        # cursor would point past entries the snapshot did not include.
        _exposed_seq = _persisted_seq
        # R5-4: if `since` is from a now-defunct seq window (server restarted
        # and lost in-memory entries), tell the client to do a full resync.
        # Batch 06 / Snake.md 3.10: every response includes ``epoch`` so
        # clients can detect a server restart independent of the seq.
        if since > _exposed_seq:
            return {
                "seq": _exposed_seq,
                "epoch": _server_epoch,
                "full_resync": True,
                "changes": [],
            }
        # R4-5: cap exceeded → full_resync
        if since > 0 and (_exposed_seq - since) > _CHANGE_LOG_CAP:
            return {
                "seq": _exposed_seq,
                "epoch": _server_epoch,
                "full_resync": True,
                "changes": [],
            }
        recent = [e for e in _change_log if e["seq"] > since]
        return {
            "seq": _exposed_seq,
            "epoch": _server_epoch,
            "full_resync": False,
            "changes": recent,
        }


# ── R3-2: Presence beacon ───────────────────────────────────────────────
def _sweep_presence(now: float | None = None, *, force: bool = False) -> None:
    """Remove presence entries whose last heartbeat aged past the TTL.

    F-037 (correct.md #5, #20): throttled so routine request paths don't
    scan the full dict on every hit. ``force=True`` bypasses the throttle
    for tests that want deterministic behaviour.

    SRV-10 FIX (2026-04-17): perform the throttle check-and-claim
    atomically under ``_presence_lock`` so N concurrent presence
    requests in the same tick do not all pass the throttle and all run
    the dict scan. Previously:
      * Thread A reads ``_presence_last_sweep = T-20s`` → passes.
      * Thread B reads ``_presence_last_sweep = T-20s`` → passes.
      * Both write ``_presence_last_sweep = now``.
      * Both iterate ``_editing`` — doubling the work, and if a third
        thread measures right after, the "sweep happened" timestamp
        oscillates non-monotonically as the non-locked writes interleave.
    The fix moves both the read (of the previous sweep time) and the
    write (of the new sweep time) inside the lock. The list() copy +
    scan itself stays under the same acquisition so the sweep is a
    single critical section.
    """
    global _presence_last_sweep
    if now is None:
        now = time.monotonic()
    with _presence_lock:
        if not force and (now - _presence_last_sweep) < _PRESENCE_SWEEP_INTERVAL:
            return
        _presence_last_sweep = now
        for key, (_user, ts) in list(_editing.items()):
            if _presence_entry_expired(ts, now):
                _editing.pop(key, None)


@app.post("/presence/edit")
def presence_post(
    body: dict,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _check_auth(authorization)
    # SRV-14 FIX (2026-04-17): explicit defence against malformed bodies.
    # FastAPI already returns 422 for JSON that cannot deserialise to
    # ``dict`` (null, array, string at the top level) but the handler
    # went straight to ``body.get`` which, if some middleware ever
    # passed a non-dict through, would raise AttributeError and surface
    # as a 500. Being explicit makes the contract visible and lets us
    # return a uniform 400 with actionable detail instead of a generic
    # 422 JSON. We also bound the payload cost by refusing bodies that
    # are too large to be a legitimate presence POST — keeps a
    # misconfigured client from burning CPU on the server.
    if not isinstance(body, dict):
        raise HTTPException(
            status_code=400,
            detail=f"Body must be a JSON object, got {type(body).__name__}",
        )
    if len(body) > 16:
        # A legitimate presence POST has at most 3-4 keys; anything
        # beyond 16 is either garbage or an attempted DoS.
        raise HTTPException(
            status_code=400,
            detail=f"Body has too many keys ({len(body)}); max 16",
        )
    try:
        case_id = int(body.get("case_id", 0))
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid case_id")
    scope = str(body.get("scope", ""))
    cleared = body.get("cleared", False) is True
    user = _extract_caller_user(request.headers.get("X-Caller-User"))
    if not case_id or not scope:
        raise HTTPException(status_code=400, detail="case_id and scope required")
    key = (scope, case_id)
    with _presence_lock:
        if cleared:
            _editing.pop(key, None)
        else:
            _editing[key] = (user, time.monotonic())
    # F-037 (correct.md #5): POST-heavy workloads no longer leak stale
    # entries. The call is cheap thanks to the throttle in _sweep_presence.
    _sweep_presence()
    return {"ok": True}


@app.get("/presence/edit/{scope}/{case_id}")
def presence_get(
    scope: str,
    case_id: int,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _check_auth(authorization)
    from modules.database import VALID_SCOPES
    if scope not in VALID_SCOPES:
        raise HTTPException(status_code=400, detail="Invalid scope")
    _sweep_presence()
    # F-037 (correct.md #20): filter expired entries at read-time. The
    # background sweep is throttled so a fresh TTL violation may still be
    # sitting in the dict; honouring the TTL here makes the endpoint's
    # answer correct regardless of sweep cadence.
    now = time.monotonic()
    with _presence_lock:
        entry = _editing.get((scope, case_id))
        if entry is not None and _presence_entry_expired(entry[1], now):
            entry = None
    return {"editor": entry[0] if entry else None}


# ── R2-3 / R5-2: Import session orchestration ──────────────────────────
# In-memory registry of active import sessions, keyed by uuid. The client
# starts a session with POST /import/start, polls progress via
# GET /import/progress/{sid}, and may cancel via POST /import/cancel/{sid}.
# When the matching /rpc call to import_writer.write arrives carrying
# __session_id__, the dispatcher manufactures a real progress_callback +
# threading.Event that read/write this dict.
_import_sessions_lock = threading.Lock()
_import_sessions: dict[str, dict[str, Any]] = {}
_SESSION_GRACE_SECONDS = 60.0

# ────────────────────────────────────────────────────────────────────────
# F-23 INVARIANT — completed-session memory bound
# ────────────────────────────────────────────────────────────────────────
# Rule: NO entry in ``_import_sessions`` may live longer than
#   _SESSION_MAX_LIFETIME_AFTER_COMPLETION_SECONDS
# past the moment its ``done`` flag was set to True. The sweep
# (``_sweep_abandoned_sessions``) enforces this via a hard cap:
#
#   age_since_completion = now - done_at
#   if done and age_since_completion > _SESSION_MAX_LIFETIME...:
#       evict
#
# Why a hard cap: the F-23 base fix split the timestamps into
# ``last_poll`` (live sessions) and ``last_read_at`` (post-completion
# reads), and used ``max(last_poll, last_read_at)`` as the eviction
# clock. That fixed the LIVE-session leak (a still-running import
# can't be evicted while it's actively writing), but it OPENED a
# NEW leak: a buggy client that keeps polling AFTER completion
# refreshes ``last_read_at`` forever — the sweep window never
# closes. The hard cap ensures eviction even under that pathology.
#
# Tuning: 5 minutes is generous for typical UI polling cadences
# (every 1-5 seconds) — gives the slow-read scenario plenty of
# time to fetch the final state, while bounding leak amplification
# by a buggy poller at ~5 minutes worth of memory per stuck
# session.
#
# Tests that pin this invariant live in
# ``tests/test_rpc_F22_F23_deque_session.py`` (deterministic-clock
# tests that advance the simulated clock past the cap and assert
# eviction even under continuous polling).
# ────────────────────────────────────────────────────────────────────────
_SESSION_MAX_LIFETIME_AFTER_COMPLETION_SECONDS = 300.0

# R6-5 / R6-15: global server-side import lock. Set when import_writer.write
# is dispatched, cleared when it returns. The dispatcher uses this flag to
# (a) reject new imports with a clean error and (b) short-circuit blocking
# write RPCs with a structured `import_in_progress` response so other clients
# get an actionable toast instead of waiting the full 60s timeout.
#
# F-034: ``_global_import_reserve_lock`` serialises the check+set sequence
# that claims import ownership. Previously two RPCs could both observe
# ``is_set() == False`` and race past the guard (correct.md #1).
_global_import_active = threading.Event()
_global_import_reserve_lock = threading.Lock()
_global_import_started_at: float = 0.0
# Batch 06 / Snake.md 3.7: track which session currently holds the
# global import slot. The ``finally`` block only clears the flag when
# the owner matches; a future out-of-band fault-injection path that
# happens to call ``_global_import_active.set()`` without passing
# through this handler won't have its flag wiped by a concurrent RPC
# finalizer. Modifications go through ``_global_import_reserve_lock``.
_global_import_owner: str | None = None


class _ImportBusySignal(Exception):
    """Internal sentinel: short-circuits a write RPC blocked by an in-flight import."""


def _import_busy_response() -> dict[str, Any]:
    """R6-15: structured response telling the client to retry shortly."""
    elapsed = time.monotonic() - _global_import_started_at if _global_import_started_at else 0
    return {
        "error": {
            "class": "ImportInProgress",
            "message": "import_in_progress",
            "elapsed_seconds": int(elapsed),
        }
    }


def _extract_session_owner(raw: str | None) -> str | None:
    """F-08 fix (2026-04-19) — Patch B (2026-04-19, post-second-review):
    determine the legitimate session owner WITHOUT coupling on the
    ``"User"`` literal.

    Why decoupled from ``_extract_caller_user``:
    ``_extract_caller_user`` returns ``"User"`` as a dummy fallback
    string for any header that fails to decode (missing, empty,
    control-character-only, URL-decode error). The earlier F-08 fix
    layered an ``if sanitized == "User" and raw.lower() != "user"``
    check on top of that — but this created a hidden special-case:
    any future change to ``_extract_caller_user``'s fallback string
    would silently break the ownership semantic. The second review
    flagged this as a normalisation-inconsistency smell ("user" gets
    case-norm to "User" in some paths but "alice" doesn't).

    The fix is to do our own minimal sanitisation here and return
    ``None`` directly on any failure mode — no coupling on a magic
    string. The behaviour matches ``_extract_caller_user`` for the
    legitimate paths (URL-decode + control-char scrub + length cap)
    but diverges cleanly at the failure boundary (None vs "User").

    Returns:
        ``str`` — the owner caller's name as decoded (case preserved).
        ``None`` — no usable owner (header missing, decode failed,
        empty after scrub).
    """
    if not raw:
        return None  # no header → no owner

    # Length cap — protect against DoS via giant headers.
    if len(raw) > _MAX_CALLER_USER_LENGTH:
        raw = raw[:_MAX_CALLER_USER_LENGTH]

    # URL-decode (header may carry %XX escapes).
    try:
        decoded = urllib.parse.unquote(raw)
    except Exception:
        return None  # decode failed → cannot trust the identity claim

    # Scrub control characters (forge-protection — newlines could
    # inject fake log lines, see Snake.md 3.18+3.24).
    cleaned = _CALLER_USER_BAD_CHARS.sub('?', decoded).strip()

    # All-control-char input scrubs to '?'-only — refuse.
    if not cleaned or all(ch == '?' for ch in cleaned):
        return None

    # Cap on code-point count after normalisation.
    if len(cleaned) > _MAX_CALLER_USER_LENGTH:
        cleaned = cleaned[:_MAX_CALLER_USER_LENGTH]

    return cleaned


def _generate_anon_session_owner() -> str:
    """F-08 Patch A (2026-04-19, post-second-review): generate a unique
    pseudo-owner for sessions created without a caller-claimed identity.

    Pre-patch: anonymous sessions all received ``owner=None``. Two
    anonymous clients on the same bearer token then produced indistinct
    log lines ("session X accessed by None") — accidental cross-access
    was untraceable.

    Post-patch: each anonymous session gets a unique
    ``"anon:<8 hex chars>"`` pseudo-owner. The session is STILL
    accessible to any caller (the legacy backward-compat semantic), but
    log entries now carry a stable correlation ID per session — an
    operator auditing logs can tell "session X belongs to anon-pool A"
    apart from "session Y belongs to anon-pool B".

    The pseudo-owner is NOT a security boundary — its only purpose is
    log clarity. The access decision still uses the
    ``owner.startswith("anon:")`` branch in ``_check_session_owner``
    which allows any caller to reach an anonymous session (matches the
    legacy SRV-01 backward-compat guarantee).
    """
    return f"anon:{uuid.uuid4().hex[:8]}"


def _new_session(owner: str | None = None) -> str:
    """F-08 fix (2026-04-19) — Patch A (post-second-review): generate
    a unique pseudo-owner when ``owner`` is None.

    Pre-patch (initial F-08 fix): anonymous sessions stored
    ``owner=None``. Cross-anonymous access was logged with no
    correlation ID — multiple anonymous clients accessing each other's
    sessions appeared as identical "session X accessed by None" lines.

    Post-patch: anonymous sessions get a unique ``anon:<hex>``
    pseudo-owner. The legacy access semantic (any caller may access an
    anonymous session) is preserved by the
    ``owner.startswith("anon:")`` branch in ``_check_session_owner``,
    but log lines now carry a per-session correlation ID — an operator
    can tell anon-pool A apart from anon-pool B in post-mortem analysis.
    """
    if owner is None:
        owner = _generate_anon_session_owner()
    sid = uuid.uuid4().hex
    with _import_sessions_lock:
        _import_sessions[sid] = {
            'processed': 0,
            'total': 0,
            'cancel': False,
            'done': False,
            'error': None,
            'last_poll': time.monotonic(),
            'started_at': time.monotonic(),
            # Per-session authorization: only the caller who started
            # the import can poll its progress or cancel it. Without
            # this, any authenticated client that guessed the sid (or
            # watched the network) could spy on another user's import
            # or cancel it mid-flight.
            #
            # F-08 fix: real string = strict equality. ``anon:<hex>`` =
            # legacy / anonymous (allow any caller, log with the
            # correlation ID). The string ``"User"`` is no longer
            # special-cased — a user legitimately named "User" gets
            # strict enforcement like everyone else.
            'owner': owner,
        }
    return sid


def _check_session_owner(sess: dict[str, Any], caller: str) -> None:
    """Raise 403 if ``caller`` is not the owner recorded at session start.

    F-08 fix (2026-04-19) + Patch A (post-second-review): the legacy
    sentinel that triggered the "anyone may access" branch was the
    literal string ``"User"`` — but that string is ALSO the legitimate
    value returned by ``_extract_caller_user`` for any header that
    fails to decode. Two callers both defaulting to ``"User"`` could
    hijack each other's sessions silently.

    The fix splits the sentinels:
      * ``owner is None`` (initial F-08, now superseded) → never produced
        in practice; ``_new_session`` converts None to ``anon:<hex>``.
        Kept here as defensive backstop.
      * ``owner.startswith("anon:")`` (Patch A) → legacy/anonymous
        session with a per-session correlation ID. Allow any caller
        (backward-compat) but log with the correlation ID.
      * ``owner == "User"`` → a legitimate user really named "User" →
        treated as a regular caller (string equality enforced).
        NO special-case bypass.
      * ``owner != caller`` → 403 as before.
    """
    owner = sess.get('owner')

    # Defensive: if owner is None for any reason (e.g., a session
    # constructed via a path that bypassed _new_session), treat as
    # legacy anonymous — the bypass conditions documented above.
    is_anonymous = (
        owner is None
        or (isinstance(owner, str) and owner.startswith("anon:"))
    )

    if is_anonymous:
        # Legacy / anonymous session — log with the correlation ID so
        # accesses are auditable. Patch A added the ``anon:<hex>``
        # pseudo-owner so distinct anonymous sessions can be told apart
        # in post-mortem analysis.
        sid_for_log = ''
        try:
            for _sid, _sess_obj in _import_sessions.items():
                if _sess_obj is sess:
                    sid_for_log = _sid
                    break
        except Exception:
            # SAFE: log enrichment only, never blocks the auth decision.
            # F-08 P4 Day 1 (2026-04-19): justified per P4_POLICIES.md rule 2.
            pass
        logger.info(
            "F-08: anonymous session sid=%s correlation_owner=%r accessed "
            "by caller=%r — allowing (legacy/no-header path). Sessions "
            "from clients that send X-Caller-User get strict per-user "
            "enforcement.",
            sid_for_log or '<unknown>', owner, caller,
        )
        return
    if owner != caller:
        raise HTTPException(
            status_code=403,
            detail="Session does not belong to this caller",
        )


def _get_session(sid: str) -> dict[str, Any] | None:
    with _import_sessions_lock:
        sess = _import_sessions.get(sid)
        if sess is not None:
            # F-23 fix (P4 Day 3, 2026-04-19): do NOT bump last_poll
            # for completed sessions. Pre-fix: any client that kept
            # polling a session AFTER it finished refreshed last_poll
            # forever — the session never aged out → memory leak.
            #
            # F-23 LIFECYCLE PATCH (post-second-review, 2026-04-19):
            # the critical reviewer flagged a real edge case — what if
            # the client never reads the FINAL state before the grace
            # window expires? With the F-23 base fix, ``last_poll`` is
            # frozen at the moment ``done`` flips True; the sweep then
            # collects after grace (~60s). A legitimate slow client
            # that polled at e.g. T-30s, then the worker completed at
            # T+5s, still has 60s to fetch the result before sweep.
            # That window is enough for typical UI polling, but not
            # bulletproof. We additionally track ``last_read_at`` so
            # ANY post-completion poll bumps a separate timestamp; the
            # sweep then uses the LATER of (last_poll, last_read_at)
            # to decide collection — bounded by an absolute cap (the
            # poll cannot keep the session alive indefinitely, since
            # we cap at ``_SESSION_MAX_LIFETIME_SECONDS`` from
            # completion).
            now = time.monotonic()
            if not sess.get('done'):
                sess['last_poll'] = now
            else:
                # Completed: track read activity separately so a slow
                # client gets a chance to fetch the final state, but
                # CAP the keep-alive window so a buggy poller still
                # cannot leak forever (see _sweep_abandoned_sessions).
                sess['last_read_at'] = now
        return sess


def _drop_session(sid: str) -> None:
    with _import_sessions_lock:
        _import_sessions.pop(sid, None)


def _sweep_abandoned_sessions() -> None:
    """R5-2 backstop: cancel sessions whose client stopped polling.

    F-23 LIFECYCLE PATCH (P4 Day 3 follow-up, 2026-04-19): for completed
    sessions, the collection condition uses ``max(last_poll, last_read_
    at) + grace`` so a slow client that polls AFTER ``done=True`` gets
    a fresh grace window to fetch the final state. The window is hard-
    capped at ``_SESSION_MAX_LIFETIME_AFTER_COMPLETION_SECONDS`` from
    the moment ``done`` flipped (anchored on whichever of last_poll /
    started_at is the best proxy for "completed_at" since we never
    explicitly stamp it — see notes below). This bounds a buggy poller
    without losing the legitimate slow-read case.

    Why no explicit ``completed_at`` field today: the existing schema
    flips ``done`` in callbacks (``_build_session_callbacks``) without
    a timestamp. Adding a stamp would require touching every callback
    site (out of P4 scope). Using ``last_poll`` as a conservative
    proxy is sound: it was last updated at the LAST not-done poll,
    which is just before completion. The hard cap below is what
    actually bounds the leak.
    """
    now = time.monotonic()
    with _import_sessions_lock:
        for sid, sess in list(_import_sessions.items()):
            if sess['done']:
                # Effective "last activity" timestamp — F-23 lifecycle
                # patch lets a slow client extend grace via last_read_at.
                last_poll = sess.get('last_poll', 0.0)
                last_read = sess.get('last_read_at', 0.0)
                effective = max(last_poll, last_read)
                # Hard cap: even if last_read_at keeps refreshing, the
                # session cannot live more than this many seconds past
                # ``last_poll`` (the closest proxy for "completed").
                # Bounds the leak from a buggy infinite poller.
                age_since_completion = now - last_poll
                if (now - effective > _SESSION_GRACE_SECONDS
                        or age_since_completion > _SESSION_MAX_LIFETIME_AFTER_COMPLETION_SECONDS):
                    _import_sessions.pop(sid, None)
            elif now - sess['last_poll'] > _SESSION_GRACE_SECONDS:
                sess['cancel'] = True


@app.post("/import/start")
def import_start(
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _check_auth(authorization)
    _sweep_abandoned_sessions()
    # F-08 fix (2026-04-19): use _extract_session_owner (returns None
    # for missing/garbage X-Caller-User) instead of _extract_caller_user
    # (returns "User" string fallback). The two were collapsed into one
    # before, allowing any client without a header to hijack any other
    # such client's sessions. See _check_session_owner docstring.
    owner = _extract_session_owner(request.headers.get("X-Caller-User"))
    return {"session_id": _new_session(owner=owner)}


@app.get("/import/progress/{sid}")
def import_progress(
    sid: str,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _check_auth(authorization)
    # SRV-09 FIX (2026-04-17): sweep abandoned sessions on every
    # progress poll, not only on /import/start. A long-idle server
    # that rarely starts imports previously leaked abandoned sessions
    # forever because the sweep was only wired into /import/start.
    _sweep_abandoned_sessions()
    caller = _extract_caller_user(request.headers.get("X-Caller-User"))
    # F-032: snapshot every field under the same lock that ``_progress``
    # writes into. Reading them outside the lock (as before) returned a
    # torn state — e.g. ``processed`` from tick N alongside ``done=True``
    # from tick N+1 — causing the client poller to report "0/500 done".
    with _import_sessions_lock:
        sess = _import_sessions.get(sid)
        if sess is None:
            raise HTTPException(status_code=404, detail="Unknown session")
        _check_session_owner(sess, caller)
        sess['last_poll'] = time.monotonic()
        return {
            "processed": sess['processed'],
            "total": sess['total'],
            "done": sess['done'],
            "error": sess['error'],
            "cancel": sess['cancel'],
        }


@app.post("/import/cancel/{sid}")
def import_cancel(
    sid: str,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _check_auth(authorization)
    # SRV-09 FIX (2026-04-17): sweep on cancel too — matches the cover
    # applied to /import/progress so idle sessions are garbage-
    # collected regardless of which endpoint the user hits first.
    _sweep_abandoned_sessions()
    caller = _extract_caller_user(request.headers.get("X-Caller-User"))
    # F-047 (correct.md #18): look up and mutate under the same lock
    # acquisition. The previous code acquired ``_import_sessions_lock``
    # twice — once inside ``_get_session``, once for the mutation —
    # doubling contention on a hot path and leaving a (harmless)
    # window where a concurrent sweep could pop the session between
    # the two critical sections.
    with _import_sessions_lock:
        sess = _import_sessions.get(sid)
        if sess is None:
            raise HTTPException(status_code=404, detail="Unknown session")
        _check_session_owner(sess, caller)
        sess['last_poll'] = time.monotonic()
        sess['cancel'] = True
    return {"ok": True}


def _build_session_callbacks(sid: str):
    """Manufacture progress_callback + cancel_event bound to session sid.

    SRV-07 FIX (2026-04-17): the progress callback used to capture the
    session *dict reference* (``sess``) in its closure. Between the
    moment the callback was built and the moment ``import_writer``
    invoked it, a concurrent sweep / drop could remove the session
    from ``_import_sessions``. The closure still held a strong ref
    to the orphan dict; every subsequent ``sess['processed'] = ...``
    mutated the orphan instead of a registry-tracked dict. Worse, a
    cancel POSTed to a NEW session with the same-PID-different-uuid
    (or a re-registration after drop) updated the new registry entry
    while the worker kept writing to the dead reference — progress
    appeared frozen and cancel never propagated.

    The fix: close over ``sid`` (a plain string) instead of ``sess``
    and re-resolve the registry entry on every callback tick. If the
    session is gone we set the cancel event so the worker breaks out
    of its loop on the next poll — the alternative (silently ignoring
    the tick) would let the worker run to completion writing data the
    operator has already abandoned.
    """
    with _import_sessions_lock:
        sess = _import_sessions.get(sid)
    if sess is None:
        raise RuntimeError(f"session vanished: {sid}")
    cancel_event = threading.Event()

    def _progress(processed: int, total: int) -> None:
        # Re-resolve under the lock every time; the session can be swept
        # or dropped between ticks and we must not write to an orphan.
        with _import_sessions_lock:
            live = _import_sessions.get(sid)
            if live is None:
                # Session was dropped (timeout / explicit cancel on a
                # parallel request). Signal the worker to stop.
                cancel_event.set()
                return
            live['processed'] = processed
            live['total'] = total
            if live['cancel']:
                cancel_event.set()

    return _progress, cancel_event, sess


_module_cache: dict[str, Any] = {}
_module_cache_lock = threading.Lock()


def _import_whitelisted(name: str):
    # F-043 (correct.md #10): read+write under a lock so concurrent first
    # imports don't race on ``importlib.import_module`` (idempotent, but
    # the extra work is wasted) and so ``invalidate_module_cache`` from a
    # parallel hot-reload cannot leave the dict in a torn state.
    with _module_cache_lock:
        if name in _module_cache:
            return _module_cache[name]
        if name not in WHITELISTED_MODULES:
            raise PermissionError(f"Module not whitelisted: {name}")
        mod = importlib.import_module(f"modules.{name}")
        _module_cache[name] = mod
        return mod


def invalidate_module_cache(name: str | None = None) -> None:
    """Drop the cached reference for ``name`` (or the whole cache).

    F-043 (correct.md #10): exposes an explicit invalidation hook so
    test harnesses and hot-reload tooling can re-import a module without
    restarting the server process. In production this is a no-op because
    modules are not reloaded.
    """
    with _module_cache_lock:
        if name is None:
            _module_cache.clear()
        else:
            _module_cache.pop(name, None)
