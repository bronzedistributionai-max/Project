"""utils/app_config.py
============================================================================
Loads %LOCALAPPDATA%/TrademarkMonitor/app_config.json once at startup and
exposes typed accessors. Defines APP_VERSION (single source of truth for
version negotiation — see F-11/R7-4).

Three roles supported (R4-13): standalone | server | client.
Schema is the merged single-file format from R7-4 (no separate
server_config.json).

Required fields per role:
    standalone: role, version
    server:     role, version, bind_host, bind_port, token,
                files_root_local, files_root_unc, staging_local, staging_unc
    client:     role, version, server_host, server_port, token,
                files_root_unc, staging_unc, staging_local

Validation is fail-loud: any missing required field raises
ConfigError with a descriptive message.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

from utils.helpers import BASE_DIR

logger = logging.getLogger(__name__)

# CFG-01 + STARTUP-01 FIX (2026-04-17): serialize all reads + writes of
# ``_config`` and the on-disk config file. Previously ``load()`` had a
# check-then-cache race (two threads both saw ``_config is None`` and
# both parsed the file) and ``save()`` could be preempted mid-write on
# Windows, leaving a truncated JSON that a concurrent reader would see
# as malformed. RLock so a load() that triggers a hook which itself
# calls get() does not deadlock.
_config_lock: threading.RLock = threading.RLock()

APP_VERSION: str = "1.0.0"

ALLOWED_ROLES: set[str] = {"standalone", "server", "client"}

CONFIG_PATH: Path = BASE_DIR / "app_config.json"

# Fail-closed threshold for bearer tokens in server/client mode. The
# wizard always generates via ``secrets.token_urlsafe(32)`` (=~43 URL-safe
# chars); any shorter value at load-time means the file was edited by
# hand or truncated by a failed save. 32 is a conservative floor that
# still rejects empty / small typos while keeping the wizard-generated
# value comfortably inside the allowed range.
_MIN_TOKEN_LENGTH: int = 32

_REQUIRED_BY_ROLE: dict[str, tuple[str, ...]] = {
    "standalone": ("role", "version"),
    "server": (
        "role", "version", "bind_host", "bind_port", "token",
        "files_root_local", "files_root_unc", "staging_local", "staging_unc",
    ),
    "client": (
        "role", "version", "server_host", "server_port", "token",
        "files_root_unc", "staging_unc", "staging_local",
    ),
}

_DEFAULTS: dict[str, Any] = {
    "rpc_log_level": "warning",
    "default_query_limit": 2000,
    "max_workers": 16,
    "secondary_backup_path": "",      # R4-14: disaster-recovery backup target
    "backup_retention_count": 30,     # R7-2: deferred until step 71
    "auto_backup_interval_hours": 6,  # R4-14
    # ── Tuning knobs surfaced by the study.md audit ─────────────────
    # M5: WAL autocheckpoint threshold (pages). 200 pages ≈ 800 KB is
    # aggressive for SSD but can stall writers on slow SMB shares.
    # Operators with latency-sensitive LAN storage can raise this to
    # e.g. 1000 (≈ 4 MB) so the checkpoint fires less often.
    "db_wal_autocheckpoint_pages": 200,
    # M5: hard cap on WAL file growth. Above this, new writes fail
    # loudly rather than silently growing a multi-GB WAL.
    "db_wal_size_limit_bytes": 67_108_864,  # 64 MB
    # M9: in-memory change-log ring. A client offline longer than this
    # many entries need a ``full_resync`` on reconnect. 10 000 covers
    # ~100 days at 100 changes/day — tunable for high-churn shops.
    "change_log_ring_capacity": 10_000,
    # M9: on-disk change-log retention. Set to 0 to keep forever.
    "change_log_retention_days": 30,
    # L4: server watchdog probe timeout. 5 s is fine on a healthy LAN
    # but triggers false positives against a slow server (warm-up,
    # AV scan). Raise on flaky networks.
    "watchdog_probe_timeout_seconds": 5.0,
    # UPLD-01 (2026-04-22): ``stage-atomic-promote`` timeout — the
    # max wall-clock budget for the mkdir→marker→rename sequence that
    # creates the UUID-named staging directory on the SMB share before
    # the client copies the Excel file into it. 10 s covers a healthy
    # LAN SMB, but first-connect overhead, VPN hops, or AV scanning
    # the share can legitimately push rename latency to ~15-30 s on
    # some deployments. Symptom on the client: "UNC operation
    # 'stage-atomic-promote' did not finish within 10.0s — the server
    # or SMB share is unreachable". Raise to 30-60 s on those
    # deployments. This does NOT fix SMB credential / logon failures
    # such as WinError 1326; those must be solved by signing into the
    # share correctly. Clamped to [1, 300] at read-time so a typo
    # cannot brick uploads.
    "staging_promote_timeout_seconds": 10.0,
    # L4: server watchdog poll interval. 30 s is a sensible default.
    "watchdog_poll_interval_seconds": 30.0,
    # L6: FTS5 index rebuild retry budget during an import. Raising
    # above 1 helps on transient SMB hiccups but trades import time.
    "fts_rebuild_retry_budget": 1,
    # Issue 014 follow-up (2026-04-19): how long the settings window
    # waits for an in-flight ``_restore_worker`` to finish on close.
    # Restore is not cancel-safe mid-copy (a half-applied DB is
    # corruption), so the wait MUST exceed the worst-case copy time or
    # the close path falls through the timeout into the exact teardown
    # race the drain was added to prevent. 30 s covers a few hundred
    # MB on local SSD or a healthy LAN; operators with multi-GB DBs on
    # slow SMB must raise this. Also used as a floor below which the
    # window will not close even if the restore is taking "longer than
    # expected" — 0 disables the wait (not recommended).
    "settings_restore_worker_wait_timeout_seconds": 30,
    # M2 (error.md #25): optional allowlist of caller usernames. When
    # set to a non-empty list, the server rejects every RPC whose
    # ``X-Caller-User`` header is not in the list — this defeats the
    # "curl with Authorization: Bearer <token> and X-Caller-User:
    # Administrator" audit-log forgery vector that an attacker with a
    # leaked token could otherwise use on a trusted LAN. An empty
    # list / missing key preserves the current trust-the-header
    # behaviour, so existing deployments are not disrupted.
    "allowed_caller_users": [],
    # H2 (error.md #33): per-client token registry. Each entry:
    #   {"id": "unique-label", "token": "32+ char string", "label": "optional"}
    # The server accepts any token in the list AND the legacy
    # top-level "token" field. Revoking a client = removing its entry
    # and restarting. Empty / missing list preserves the single-token
    # behaviour for deployments that haven't migrated.
    "tokens": [],
    # C1 (error.md #34): tri-state TLS auto-generation.
    #   * None / unset → auto-gen only when binding to a non-loopback
    #     host (production-like). Safe default for typical LAN deploy.
    #   * True → always auto-gen, even on loopback (e.g. dev testing
    #     of TLS paths).
    #   * False → never auto-gen. Operator is responsible for setting
    #     ``tls_cert_path`` + ``tls_key_path`` manually. Useful when
    #     a real CA-issued cert is preferred.
    # When auto-gen runs, ``tls_cert_path``, ``tls_key_path``, and
    # ``tls_fingerprint`` are populated for the next launch.
    "tls_auto_generate": None,
    "tls_fingerprint": "",
    # F-26 fix (2026-04-19): refuse to start an HTTP server on a non-
    # loopback bind unless the operator explicitly opts out. Default True
    # (secure-by-default) — without this gate, a deployment that loses
    # the ``cryptography`` package (broken venv, PyInstaller bundle
    # missing the wheel) silently downgrades from HTTPS to HTTP, sending
    # the bearer token in plaintext over the LAN. Set to False ONLY for
    # documented dev/test setups; production NEVER.
    "tls_required": True,
}


class ConfigError(Exception):
    """Raised when app_config.json is missing, malformed, or invalid."""


_config: dict[str, Any] | None = None


def exists() -> bool:
    """True if app_config.json is present (used by first-run dialog)."""
    return CONFIG_PATH.exists()


def load(path: Path | None = None) -> dict[str, Any]:
    """Load and validate the config file. Cached after first call."""
    global _config
    # STARTUP-01 FIX (2026-04-17): hold the lock across the
    # check-then-cache so two concurrent callers do not both parse the
    # file and race on the final assignment. The double-check pattern
    # inside the lock preserves the zero-cost fast path for the common
    # already-cached case.
    with _config_lock:
        if _config is not None and path is None:
            return _config

        target = path or CONFIG_PATH
        if not target.exists():
            raise ConfigError(f"Config file not found: {target}")

        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Malformed JSON in {target}: {exc}") from exc

        if not isinstance(raw, dict):
            raise ConfigError(
                f"Config root must be an object, got {type(raw).__name__}"
            )

        role = raw.get("role")
        if role not in ALLOWED_ROLES:
            raise ConfigError(
                f"Invalid role {role!r}. Must be one of: {sorted(ALLOWED_ROLES)}"
            )

        missing = [k for k in _REQUIRED_BY_ROLE[role] if k not in raw]
        if missing:
            raise ConfigError(
                f"Missing required fields for role={role!r}: {missing}"
            )

        # F-005 (audit fix): every required PATH-shaped field must be a
        # NON-EMPTY string. The pre-fix `k not in raw` check above only
        # caught keys that were absent from the JSON object; an empty
        # string slipped through, was merged into ``_config``, and
        # downstream code interpreted ``Path("")`` as the process
        # current working directory.
        #
        # Concrete failure pre-fix: a server config with
        # ``"files_root_local": ""`` made ``utils.files_root.get()``
        # return ``Path("")``, which Python resolves to the CWD. Every
        # attachment created/opened/deleted by the server then targeted
        # folders under whatever directory the process happened to be
        # launched from — outside the intended share root. The same
        # shape applies to every other path-typed field for both
        # server and client roles, so we enforce the invariant
        # uniformly here instead of bolting per-field checks onto the
        # downstream consumers.
        #
        # Bearer token + numeric port fields are NOT covered by this
        # gate because their dedicated validators below already enforce
        # their own type/length contracts.
        _PATH_FIELDS_BY_ROLE: dict[str, tuple[str, ...]] = {
            "server": (
                "files_root_local", "files_root_unc",
                "staging_local", "staging_unc",
            ),
            "client": (
                "server_host",
                "files_root_unc", "staging_unc", "staging_local",
            ),
        }
        for _path_field in _PATH_FIELDS_BY_ROLE.get(role, ()):
            _v = raw.get(_path_field)
            if not isinstance(_v, str) or not _v.strip():
                raise ConfigError(
                    f"role={role!r}: required field {_path_field!r} must "
                    f"be a non-empty string — got {_v!r}. An empty value "
                    f"would make downstream Path() lookups resolve to "
                    f"the process current directory, silently misrouting "
                    f"attachment / staging / RPC traffic. See audit "
                    f"finding F-005."
                )

        # Fail-closed token validation. An empty or pathologically short
        # token silently disables authentication at the RPC layer (rpc_app
        # treats ``_token == ""`` as "auth disabled" and logs a WARNING),
        # which is a catastrophic misconfiguration — a single accidental
        # blank value in app_config.json opens the server to every host on
        # the LAN. Server/client roles both REQUIRE a real 32+ byte token;
        # the wizard already generates one of that length via
        # ``secrets.token_urlsafe(32)``, so any shorter value at load time
        # indicates tampering or a broken edit.
        # Pre-decrypt shape check: token must be a non-empty string. Length
        # is re-validated AFTER decryption (MAIN-14 fix below).
        if role in {"server", "client"}:
            _tok_field = raw.get("token")
            if not isinstance(_tok_field, str) or not _tok_field:
                raise ConfigError(
                    f"role={role!r} requires a bearer token in "
                    f"app_config.json — refusing to start so authentication "
                    f"is never silently disabled. Re-run the first-run "
                    f"wizard to regenerate."
                )

        # Batch 05 / Snake.md 7.20: if the on-disk token is a DPAPI
        # envelope, decrypt it in memory so every downstream caller
        # (rpc_app.configure, api_client.configure) sees a plaintext
        # string as before. Legacy plaintext tokens pass through
        # untouched — they'll be re-encrypted on the next ``save``.
        raw_token = raw.get("token")
        if raw_token:
            try:
                from utils import secret_store
                raw["token"] = secret_store.decrypt(raw_token)
            except RuntimeError as exc:
                raise ConfigError(str(exc)) from exc

        # MAIN-14 FIX (2026-04-17): validate the PLAINTEXT token length
        # AFTER decryption. The previous check ran against the on-disk
        # value, which for a DPAPI envelope is always well over 32 chars
        # (base64 overhead). A developer mistakenly shipping an encrypted
        # envelope whose plaintext was "test" would bypass the guard. Now
        # we gate on the actual bearer token that will be sent over the
        # wire.
        if role in {"server", "client"}:
            _plain = raw.get("token")
            if not isinstance(_plain, str) or len(_plain) < _MIN_TOKEN_LENGTH:
                raise ConfigError(
                    f"role={role!r} requires a bearer token of at least "
                    f"{_MIN_TOKEN_LENGTH} characters (plaintext) — "
                    f"refusing to start so authentication is never silently "
                    f"disabled. Re-run the first-run wizard to regenerate."
                )

        merged = {**_DEFAULTS, **raw}
        if path is None:
            _config = merged
        return merged


def save(config: dict[str, Any], path: Path | None = None) -> None:
    """Write ``config`` to disk, encrypting the bearer token at rest.

    Batch 05 / Snake.md 7.20: on every save we re-encrypt the token
    with DPAPI (Windows user scope). A legacy plaintext config
    migrates on the first save — the on-disk file then has
    ``"token": "dpapi:<base64>"`` instead of the plaintext value.

    CFG-01 FIX (2026-04-17): three hardening changes rolled in.

    1. **Fail-hard on encryption error.** The previous behaviour was
       ``logger.error(...)`` then write the PLAINTEXT token to disk.
       That silently downgraded security: on any DPAPI hiccup the
       bearer token — which grants full server access on the LAN —
       landed in cleartext next to the rest of the config. Now a
       failed ``secret_store.encrypt`` aborts the save with
       ``ConfigError``; the caller surfaces it, nothing is written,
       and the previous on-disk file is untouched.
    2. **Atomic write.** ``target.write_text()`` is NOT atomic — a
       concurrent reader (or a crash mid-write) saw truncated JSON
       which load() then rejected as malformed, corrupting the app's
       view of its own config. We now write to a sibling ``.tmp`` and
       ``os.replace`` it into place. On the same filesystem
       ``os.replace`` is atomic on both Windows and POSIX.
    3. **Single-writer serialization.** Holding ``_config_lock`` for
       the whole save prevents two threads from racing on the .tmp
       path (each would overwrite the other's .tmp before the final
       rename) and from interleaving with a concurrent ``load()``
       that might otherwise read a stale cache after we've replaced
       the file.

    Issue 009 FIX (2026-04-18): **invalidate the cached ``_config``
    when saving the canonical path.** The previous behaviour was to
    leave ``_config`` untouched — correct only while every caller
    used the mutate-in-place pattern (``cfg = load(); cfg[k] = v;
    save(cfg)``) where ``cfg IS _config``. A defensive caller that
    did ``cfg = dict(load()); cfg[k] = v; save(cfg)`` would write
    the new values to disk while ``_config`` kept the old ones, so
    every subsequent ``get()`` returned stale data for the rest of
    the process lifetime. We now clear ``_config`` at the end of a
    successful save to the canonical path; the next ``get()`` /
    ``load()`` re-reads from disk. When ``path`` is supplied (tests,
    export helpers) the cache is untouched — that path never fed the
    global cache in the first place.
    """
    target = path or CONFIG_PATH
    # Shallow-copy + rewrite the token so we don't mutate the caller's
    # dict in place with the encrypted form.
    to_write = dict(config)
    if to_write.get("token"):
        from utils import secret_store
        if not secret_store.is_encrypted(to_write["token"]):
            try:
                to_write["token"] = secret_store.encrypt(to_write["token"])
            except Exception as exc:
                # CFG-01 FIX: fail-hard. Do NOT silently write plaintext.
                logger.critical(
                    'app_config.save: token encryption failed (%s) — '
                    'refusing to write config to avoid storing the bearer '
                    'token in cleartext.', exc,
                )
                raise ConfigError(
                    f"Cannot save config: token encryption failed ({exc}). "
                    f"The config was NOT written — existing file on disk is "
                    f"preserved. This usually indicates DPAPI is unavailable "
                    f"(e.g. the Windows profile was just rebuilt). Resolve "
                    f"the encryption failure and retry."
                ) from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    # CFG-01 FIX: atomic write via temp + os.replace + single-writer lock.
    tmp_path = target.with_suffix(target.suffix + '.tmp')
    payload = json.dumps(to_write, indent=2, ensure_ascii=False)
    with _config_lock:
        try:
            tmp_path.write_text(payload, encoding="utf-8")
            os.replace(tmp_path, target)
        except Exception:
            # Best-effort cleanup of the half-written tmp so it doesn't
            # linger and confuse future saves / manual inspection.
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except Exception as _cleanup_exc:
                logger.debug(
                    'app_config.save: tmp cleanup failed: %s', _cleanup_exc,
                )
            raise
        # Issue 009 FIX (2026-04-18): invalidate the cache under the
        # same lock. The next ``load()`` / ``get()`` re-reads the new
        # file from disk. We only drop the cache for saves to the
        # canonical path — an explicit ``path=`` save is an export
        # helper that must not affect the shared cache.
        if path is None:
            global _config
            _config = None


def update_atomic(
    updates: dict[str, Any],
    *,
    skip_token_reencrypt: bool = True,
    path: Path | None = None,
) -> dict[str, Any]:
    """Atomically merge ``updates`` into the on-disk config.

    F-29 FIX (2026-04-19): closes the lost-update race between
    ``app_config.save()`` and ``tls_cert.ensure_self_signed_cert``
    (and any other path that previously wrote the JSON directly).
    The full sequence — read disk → merge → atomic replace → cache
    invalidate — runs under ``_config_lock`` so no second writer can
    slip in between the read and the write.

    ``skip_token_reencrypt=True`` (the default) preserves the
    on-disk ``"token"`` field byte-for-byte. This is the SRV-10
    invariant: a process running under a Windows identity that
    cannot decrypt the existing DPAPI envelope must NOT re-encrypt
    it, or the original identity loses the bearer token forever.
    Set ``False`` only when the caller is intentionally rotating
    the token under the same identity.

    Returns the post-merge dict (the bytes written to disk, with
    the encrypted token still encrypted). The cache is invalidated;
    the next ``get()`` re-reads from disk.

    ────────────────────────────────────────────────────────────────
    INVARIANTS (must hold across any future change to this function):
    ────────────────────────────────────────────────────────────────

      I1 — Atomicity of writes
        Either the on-disk JSON ends up containing EXACTLY the
        post-merge payload, or it is COMPLETELY unchanged. No
        observer (concurrent reader, post-crash restart) ever sees
        a partial write. Enforced by:
          (a) write to a sibling ``.tmp`` first;
          (b) ``os.replace(tmp, target)`` — atomic on both POSIX
              (rename(2)) and Windows (MoveFileExW with
              MOVEFILE_REPLACE_EXISTING). The OS guarantees no
              process sees a half-written target.

      I2 — Cache invariant
        The in-memory ``_config`` cache MUST be invalidated iff
        the on-disk file was successfully replaced AND the write
        targeted the canonical path. Order matters: we invalidate
        AFTER ``os.replace`` succeeds, never before — otherwise a
        failed replace would leave an empty cache pointing at a
        still-old file, and the next ``get()`` would re-read the
        old file (correct), but a parallel reader between the
        invalidation and the (failed) replace would see a stale
        ``_config = None`` cache miss for no benefit.

      I3 — Lock invariant
        The READ, MERGE, WRITE, and CACHE-INVALIDATE steps MUST
        all run inside the SAME ``_config_lock`` acquisition. A
        writer that releases the lock between read and write
        re-introduces the F-29 lost-update race.

      I4 — SRV-10 invariant
        With ``skip_token_reencrypt=True``, the post-merge
        ``"token"`` field MUST equal the pre-merge on-disk
        ``"token"`` field byte-for-byte. Even if the caller
        passes ``"token"`` in updates, it is overridden. This is
        defensive against accidental token rotation under the
        wrong DPAPI identity.

      I5 — No partial state on exception
        If ``write_text`` or ``os.replace`` raises:
          - Target file: UNCHANGED.
          - Cache: UNCHANGED (still pointing at the old config).
          - Tmp file: best-effort cleanup; if cleanup also fails,
            the lingering tmp is harmless (next call overwrites).

    Tests that pin these invariants live in
    ``tests/test_app_config_F29_update_atomic.py``. New tests that
    bypass these invariants must justify the deviation in the test
    docstring.
    ────────────────────────────────────────────────────────────────
    """
    target = path or CONFIG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(target.suffix + '.tmp')

    with _config_lock:
        # Read the latest disk snapshot WHILE HOLDING THE LOCK so a
        # concurrent ``save()`` cannot land between our read and write.
        raw: dict[str, Any] = {}
        if target.exists():
            # F-002 (2026-04-24): fail closed on a malformed target.
            # Pre-fix this branch caught the parse failure, reset
            # ``raw = {}``, and proceeded to merge the caller's
            # updates into the empty dict — silently OVERWRITING the
            # malformed config with a partial one (e.g. TLS bootstrap
            # would reduce a broken config to three TLS keys, losing
            # role / token / host). A missing target is still a
            # legitimate first-run bootstrap case and keeps the
            # original behaviour; an EXISTING but UNPARSEABLE target
            # is a recoverable operator problem that we now refuse to
            # paper over.
            try:
                raw = json.loads(target.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning(
                    'app_config.update_atomic: refusing to overwrite '
                    'malformed config at %s (%s). Original content '
                    'preserved for operator repair.', target, exc,
                )
                raise ConfigError(
                    f'update_atomic: cannot parse existing config '
                    f'{target}: {exc}. The original file was left '
                    f'unchanged so it can be inspected and repaired.'
                ) from exc
            if not isinstance(raw, dict):
                logger.warning(
                    'app_config.update_atomic: refusing to overwrite '
                    'non-dict config at %s (root is %s). Original '
                    'content preserved for operator repair.',
                    target, type(raw).__name__,
                )
                raise ConfigError(
                    f'update_atomic: existing config {target} has a '
                    f'{type(raw).__name__} root, expected object. '
                    f'The original file was left unchanged.'
                )

        original_token = raw.get('token')
        merged = {**raw, **updates}

        if skip_token_reencrypt:
            # Preserve the on-disk token blob byte-for-byte. Even if the
            # caller accidentally included "token" in updates we honour
            # the SRV-10 invariant unless they explicitly opt out.
            if original_token is not None:
                merged['token'] = original_token
            elif 'token' in merged and merged.get('token') is None:
                merged.pop('token', None)
        else:
            # Caller wants normal save() semantics (re-encrypt if not
            # already encrypted). Defer to save() for that path so the
            # encryption rules stay in one place.
            from utils import secret_store
            tok = merged.get('token')
            if tok and not secret_store.is_encrypted(tok):
                try:
                    merged['token'] = secret_store.encrypt(tok)
                except Exception as exc:
                    logger.critical(
                        'app_config.update_atomic: token encryption failed '
                        '(%s) — refusing to write to avoid storing the '
                        'bearer token in cleartext.', exc,
                    )
                    raise ConfigError(
                        f"update_atomic: token encryption failed ({exc}). "
                        f"The config was NOT written."
                    ) from exc

        payload = json.dumps(merged, indent=2, ensure_ascii=False)
        try:
            tmp_path.write_text(payload, encoding='utf-8')
            os.replace(tmp_path, target)
        except Exception:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except Exception as _cleanup_exc:
                logger.debug(
                    'app_config.update_atomic: tmp cleanup failed: %s',
                    _cleanup_exc,
                )
            raise

        # Invalidate the cache so the next get()/load() re-reads from
        # disk — same rule as save(): only canonical-path writes affect
        # the shared cache.
        if path is None:
            global _config
            _config = None

        return merged


def get(key: str, default: Any = None) -> Any:
    """Get a single config value (loads on first call)."""
    cfg = _config if _config is not None else load()
    return cfg.get(key, default)


def role() -> str:
    """Returns 'standalone' | 'server' | 'client'."""
    return get("role", "standalone")


def get_staging_paths() -> tuple[str, str]:
    """Returns (staging_unc, staging_local). Used by upload_staging.

    R5-7: this is called lazily so importing upload_staging without
    a config file does not fail.

    Raises:
        ConfigError: If staging paths are not configured (standalone mode).
    """
    cfg = _config if _config is not None else load()
    # F-006 fix: use .get() with an explicit ConfigError instead of bare
    # dict access that raises an opaque KeyError in standalone mode.
    unc = cfg.get("staging_unc", "")
    local = cfg.get("staging_local", "")
    if not unc or not local:
        raise ConfigError(
            "staging_unc and staging_local are required for this operation "
            f"(current role: {cfg.get('role', 'unknown')})"
        )
    return unc, local


def invalidate_cache() -> None:
    """Clear the cached config so the next load() re-reads from disk.

    F-009 fix: renamed from ``reset_for_tests`` to reflect its real usage —
    called from main._resolve_role() after the first-run wizard writes a
    new config file, and in tests to reset state between runs.
    """
    global _config
    _config = None


# Backward-compatible alias so existing tests keep working.
reset_for_tests = invalidate_cache


def set_for_tests(cfg: dict[str, Any]) -> None:
    """Test helper: inject a config dict bypassing the file."""
    global _config
    _config = {**_DEFAULTS, **cfg}
