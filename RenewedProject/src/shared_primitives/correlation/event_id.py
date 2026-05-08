"""``event_id`` generator (UUID4 hex).

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §20`:
- One event_id per published event (NOT per logical request).
- 32-char lowercase hex from UUID4.
- Used by subscribers for idempotent processing.
"""

from __future__ import annotations

import uuid


def generate_event_id() -> str:
    """Generate a fresh event_id (32-char lowercase hex from UUID4).

    Returns:
        A 32-character lowercase hexadecimal string.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §20``.
    """
    return uuid.uuid4().hex
