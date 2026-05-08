"""``request_id`` generator (UUID4 hex).

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §20`:
- One request_id per HTTP / SSE request at the Communication boundary.
- Distinct from correlation_id: a single correlation_id may span multiple requests.
- 32-char lowercase hex from UUID4.
"""

from __future__ import annotations

import uuid


def generate_request_id() -> str:
    """Generate a fresh request_id (32-char lowercase hex from UUID4).

    Returns:
        A 32-character lowercase hexadecimal string.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §20``.
    """
    return uuid.uuid4().hex
