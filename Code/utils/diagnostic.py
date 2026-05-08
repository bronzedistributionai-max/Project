"""utils/diagnostic.py
============================================================================
R7-5: thin abstraction over /diagnostic that picks the right transport
based on the current role.

- standalone / server : call rpc_app._build_diagnostic_payload() in-process
- client              : HTTP GET /diagnostic via the configured api_client

Used by the settings dialog so the same display code works in both modes.

Batch 05 / Snake.md 7.19: every string in the returned payload is
post-processed to replace the user's home directory, ``LOCALAPPDATA``,
and the app's ``BASE_DIR`` with opaque tokens. Users routinely
screenshot the diagnostic dialog and attach it to support tickets; the
unredacted form leaks their Windows username (part of ``%USERPROFILE%``)
in every absolute path.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _build_redaction_map() -> list[tuple[str, str]]:
    """Return ordered (absolute path, token) pairs. Longest first so
    nested prefixes are replaced before their shorter parents."""
    entries: list[tuple[str, str]] = []
    try:
        from utils.helpers import BASE_DIR
        entries.append((str(Path(BASE_DIR).resolve()), "{BASE_DIR}"))
    except Exception:
        pass
    for env_var, token in (
        ("LOCALAPPDATA", "{LOCALAPPDATA}"),
        ("APPDATA", "{APPDATA}"),
        ("USERPROFILE", "{USERPROFILE}"),
        ("HOME", "{HOME}"),
    ):
        raw = os.environ.get(env_var)
        if raw:
            try:
                entries.append((str(Path(raw).resolve()), token))
            except Exception:
                entries.append((raw, token))
    # Sort by path length descending so a child like %LOCALAPPDATA% is
    # replaced before its parent %USERPROFILE%.
    entries.sort(key=lambda e: len(e[0]), reverse=True)
    return entries


def _redact_value(value: Any, mapping: list[tuple[str, str]]) -> Any:
    """Recursively walk the payload and replace path prefixes in
    every string. Idempotent: a redacted value left untouched."""
    if isinstance(value, str):
        redacted = value
        for prefix, token in mapping:
            if prefix and prefix.lower() in redacted.lower():
                # Case-insensitive replace because Windows paths come
                # in mixed case ("C:\Users\Aliodeh" vs
                # "c:\\users\\aliodeh"). We find the first occurrence
                # by scanning lowercase and splicing the token in.
                low = redacted.lower()
                idx = low.find(prefix.lower())
                while idx != -1:
                    redacted = (
                        redacted[:idx] + token + redacted[idx + len(prefix):]
                    )
                    low = redacted.lower()
                    idx = low.find(prefix.lower())
        return redacted
    if isinstance(value, dict):
        return {k: _redact_value(v, mapping) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_value(v, mapping) for v in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(v, mapping) for v in value)
    return value


def _redact_payload(payload: dict[str, Any]) -> dict[str, Any]:
    mapping = _build_redaction_map()
    if not mapping:
        return payload
    return _redact_value(payload, mapping)


def redact_text(text: Any) -> Any:
    """F-008 (2026-04-24): apply the diagnostic redaction map to a
    free-form string.

    Exposed so UI surfaces that assemble human-readable diagnostic
    text themselves (e.g. ``ui.settings_window._on_diagnostic_report``,
    which produces the "Diagnostic Report" dialog + saved ``.txt``
    file) can route their output through the SAME redaction engine
    that ``_redact_payload`` uses on the structured /diagnostic
    payload. Without this hook, those surfaces bypassed the whole
    redaction layer and saved raw ``BASE_DIR`` / ``DB_PATH`` /
    ``BACKUPS_DIR`` / ``LOG_PATH`` paths — leaking the user's
    Windows username to anyone they shared the report with.

    Non-string inputs pass through unchanged so the function is safe
    to call on optional values the caller hasn't stringified yet.
    """
    if not isinstance(text, str):
        return text
    mapping = _build_redaction_map()
    if not mapping:
        return text
    return _redact_value(text, mapping)


def fetch() -> dict[str, Any]:
    """Return the current diagnostic payload, regardless of role.

    Batch 05 / Snake.md 7.19: redacts absolute paths before returning
    so screenshots attached to support tickets don't leak the Windows
    username.
    """
    try:
        from utils import app_config
        role = app_config.role() if app_config.exists() else "standalone"
    except Exception:
        role = "standalone"

    if role == "client":
        try:
            from modules import api_client
            if api_client.is_configured():
                return _redact_payload(api_client.get_diagnostic(timeout=10))
            return {"error": "api_client not configured"}
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    # server / standalone — call the helper directly (in-process, no HTTP)
    try:
        from server import rpc_app
        return _redact_payload(rpc_app._build_diagnostic_payload())
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}
