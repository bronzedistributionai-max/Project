"""Shared helpers for normalizing dynamic column names.

These helpers are intentionally client-local and side-effect free so UI code
can use them without going through the proxied ``modules.column_meta_db``
surface in client mode.
"""

from __future__ import annotations

import re


def sanitize_column_name(display_name: str) -> str:
    """Convert a display name to a valid SQLite-style column name."""
    name = re.sub(r"[^a-zA-Z0-9_]", "_", display_name.strip())
    name = re.sub(r"^[0-9]+", "", name)
    name = re.sub(r"_+", "_", name).strip("_").lower()
    if not name:
        name = "col"
    return name
