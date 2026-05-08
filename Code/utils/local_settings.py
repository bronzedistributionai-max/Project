"""utils/local_settings.py
============================================================================
Per-machine settings stored in %LOCALAPPDATA%/TrademarkMonitor/local_settings.json.
These keys are NOT shared via the DB:
    - theme                              (R-Component E)
    - START_ON_BOOT                      (R-Component E)
    - notifications_enabled_on_this_pc   (R3-6)

All other settings stay in the shared app_settings table via settings_db.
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

PATH: Path = BASE_DIR / "local_settings.json"

DEFAULTS: dict[str, Any] = {
    "theme": "light",
    "START_ON_BOOT": False,
    "notifications_enabled_on_this_pc": True,
}

# F-008 fix: serialize read-modify-write cycles so two concurrent set()
# calls cannot race and lose the first write.
_lock = threading.Lock()


class LocalSettingsError(Exception):
    """Raised when ``local_settings.json`` exists but cannot be parsed.

    F-002-class (2026-04-24): propagated from the WRITE path so a
    read-modify-write cycle cannot silently reduce a malformed file
    to a single-key dict. Read-only callers (``get`` / ``all``) keep
    their permissive degradation — a broken preferences file should
    not block reading the defaults.
    """


def _read(*, strict: bool = False) -> dict[str, Any]:
    """Load the per-machine settings file.

    F-002-class fix (2026-04-24): the ``strict`` flag controls what
    happens when the file exists but cannot be parsed.

    * ``strict=False`` (default) — for read-only callers (``get``,
      ``all``): log at ERROR and return ``{}`` so the caller falls
      back to ``DEFAULTS``. Missing preferences degrade gracefully
      into defaults. This path never mutates disk.
    * ``strict=True`` — for read-modify-write callers (``set``):
      raise ``LocalSettingsError`` so the caller refuses to overwrite
      the malformed file with a one-key dict. Same fail-closed
      contract as ``app_config.update_atomic``.
    """
    if not PATH.exists():
        return {}
    try:
        raw = json.loads(PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        if strict:
            raise LocalSettingsError(
                f"local_settings.json at {PATH} could not be parsed "
                f"({exc}). Refusing to overwrite it so the original "
                f"content stays available for repair."
            ) from exc
        logger.error("Failed to read local_settings.json: %s", exc)
        return {}
    if not isinstance(raw, dict):
        if strict:
            raise LocalSettingsError(
                f"local_settings.json at {PATH} has a "
                f"{type(raw).__name__} root, expected object. "
                f"Refusing to overwrite it."
            )
        logger.error(
            "local_settings.json root is %s, expected dict — "
            "treating as empty.", type(raw).__name__,
        )
        return {}
    return raw


def _write(data: dict[str, Any]) -> None:
    """Atomic write: write to temp file then os.replace (F-008 fix)."""
    try:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(str(tmp), str(PATH))
    except OSError as exc:
        logger.error("Failed to write local_settings.json: %s", exc)


def get(key: str, default: Any = None) -> Any:
    """Read a per-machine setting. Falls back to DEFAULTS then `default`.

    Permissive read: a malformed file degrades to defaults rather
    than propagating an error into the UI.
    """
    data = _read()
    if key in data:
        return data[key]
    return DEFAULTS.get(key, default)


def set(key: str, value: Any) -> None:  # noqa: A001
    """Persist a per-machine setting (thread-safe, atomic write).

    F-002-class (2026-04-24): reads with ``strict=True`` so a
    malformed file triggers ``LocalSettingsError`` instead of silently
    degrading to ``{}`` + overwrite. The malformed original stays on
    disk for operator repair; the failed setting raises to the
    caller so the UI can surface or log it.
    """
    with _lock:
        data = _read(strict=True)
        data[key] = value
        _write(data)


def all() -> dict[str, Any]:  # noqa: A003
    """Return all current values (DEFAULTS merged with file).

    Permissive read: same rationale as ``get``."""
    return {**DEFAULTS, **_read()}
