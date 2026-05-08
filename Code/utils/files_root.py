"""utils/files_root.py
============================================================================
Resolves the attachments root directory based on the current role.

- standalone / server : local CASE_FILES_DIR (helpers.CASE_FILES_DIR)
- client              : UNC path from app_config.json (files_root_unc)

Used by modules/file_manager.py to abstract the difference between modes
without touching the data layer.
"""

from __future__ import annotations

from pathlib import Path

from utils import helpers


def get() -> Path:
    """Return the root directory for case attachments for the current role.

    Resolution order:
      * No ``app_config.json`` on disk  → genuine standalone, return the
        local ``CASE_FILES_DIR``. This is the first-run / un-configured
        case.
      * Config file exists, role is ``client``  → return the configured
        ``files_root_unc`` UNC share.
      * Config file exists, role is ``server``  → return
        ``files_root_local`` (or ``CASE_FILES_DIR`` if that key is
        missing — the server machine owns the share locally).
      * Config file exists, role is ``standalone``  → local
        ``CASE_FILES_DIR``.

    F-001 (2026-04-24): this function USED to wrap the entire
    config-driven branch in ``except Exception: pass`` and fall back to
    ``helpers.CASE_FILES_DIR`` for *any* failure — including malformed
    JSON, missing ``files_root_unc``, token decryption errors, or a
    tampered role field. That silently redirected client attachment
    writes from the configured UNC share to the client's local disk,
    leaving the database row pointing at a file that only exists on one
    machine. The fix: if ``app_config.exists()`` is True, let
    ``ConfigError`` (and any other genuine config-resolution failure)
    propagate so the caller sees a real configuration error instead of
    a wrong filesystem root. The legitimate "no config → local" path is
    preserved for standalone first-run.

    Raises:
        app_config.ConfigError: When a config file is present on disk
            but cannot be loaded or doesn't satisfy the per-role
            invariants. Callers should surface this to the user or
            operator rather than fall back to local I/O.
    """
    from utils import app_config

    if not app_config.exists():
        # Genuine un-configured state: no config file on disk. Writing
        # to the local CASE_FILES_DIR is correct for first-run /
        # standalone usage.
        return helpers.CASE_FILES_DIR

    # A config file is present — any failure to resolve a role-specific
    # root from it is a real error. Let it propagate. See F-001 comment
    # above for the reason we no longer swallow these.
    cfg_role = app_config.role()
    if cfg_role == "client":
        unc = app_config.get("files_root_unc")
        if not unc:
            # Defence-in-depth: ``load()`` already rejects a client
            # config without ``files_root_unc`` (it's in
            # ``_REQUIRED_BY_ROLE``), so this branch should be
            # unreachable in practice. But a bypass (e.g. ``set_for_tests``
            # or a future default-change) must not silently reroute
            # writes to local disk — raise instead.
            raise app_config.ConfigError(
                "files_root_unc is missing / empty in client config; "
                "cannot route attachments to the configured share."
            )
        return Path(unc)
    if cfg_role == "server":
        # F-005 (audit fix): mirror the client branch's defence-in-depth
        # check. ``app_config.load()`` now rejects an empty
        # ``files_root_local`` at startup so a fresh config cannot reach
        # this point with a falsy value, but a bypass — set_for_tests,
        # a runtime mutation, a future default change — must NOT
        # silently fall through to ``Path("")`` (== process CWD) and
        # reroute every attachment write outside the intended share.
        local = app_config.get("files_root_local", "")
        if not isinstance(local, str) or not local.strip():
            raise app_config.ConfigError(
                "files_root_local is missing / empty in server config; "
                "refusing to fall back to the process current directory "
                "for attachment storage. See audit finding F-005."
            )
        return Path(local)
    # ``standalone`` (or any future non-networked role) uses local disk.
    return helpers.CASE_FILES_DIR
