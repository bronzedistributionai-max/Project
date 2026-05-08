"""``correlation_id`` generator (UUID4 hex).

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §20`:
- correlation_id is 32 lowercase hex chars (UUID4 .hex).
- One correlation_id per logical request / job / cycle, propagated end-to-end.
- Pure stdlib — no layer-specific concrete.
"""

from __future__ import annotations

import uuid


def generate_correlation_id() -> str:
    """Generate a fresh correlation_id (32-char lowercase hex from UUID4).

    Returns:
        A 32-character lowercase hexadecimal string (e.g.
        ``"f47ac10b58cc4372a5670e02b2c3d479"``).

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §20``.
    """
    return uuid.uuid4().hex
