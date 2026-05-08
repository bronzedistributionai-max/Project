"""``job_id`` generator (UUID4 hex).

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §20`:
- One job_id per Services & Jobs WorkerPool job.
- Distinct from correlation_id: a job may participate in a larger correlation chain.
- 32-char lowercase hex from UUID4.
"""

from __future__ import annotations

import uuid


def generate_job_id() -> str:
    """Generate a fresh job_id (32-char lowercase hex from UUID4).

    Returns:
        A 32-character lowercase hexadecimal string.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §20``.
    """
    return uuid.uuid4().hex
