"""Logging-side adapter onto the Cross-Cutting ``CorrelationContext``.

Per Phase 1 D-04 (CorrelationContext owned by ``shared_primitives``); the
Logging layer consumes that context as a read-only snapshot.

The ``CorrelationSnapshot`` here is a frozen view of the correlation
pillars at the moment a log record is emitted (per Phase 1
``CorrelationContext`` definition: correlation_id + request_id + job_id
+ user_hash + scope).
"""

from __future__ import annotations

from dataclasses import dataclass

from shared_primitives.correlation import CorrelationContext


@dataclass(frozen=True, slots=True)
class CorrelationSnapshot:
    """Frozen view of the correlation pillars (matches Phase 1 fields)."""

    correlation_id: str | None
    request_id: str | None
    job_id: str | None
    user_hash: str | None
    scope: str | None

    @classmethod
    def empty(cls) -> CorrelationSnapshot:
        """Snapshot with all pillars unset (used when no context active)."""
        return cls(
            correlation_id=None,
            request_id=None,
            job_id=None,
            user_hash=None,
            scope=None,
        )


def capture_snapshot(context: CorrelationContext | None) -> CorrelationSnapshot:
    """Capture the current correlation values from a Phase-1 context.

    Args:
        context: The ``CorrelationContext`` instance constructed by
            Lifecycle composition root and shared across the process,
            or ``None`` when no correlation has been established yet.
    """
    if context is None:
        return CorrelationSnapshot.empty()
    return CorrelationSnapshot(
        correlation_id=context.correlation_id,
        request_id=context.request_id,
        job_id=context.job_id,
        user_hash=context.user_hash,
        scope=context.scope,
    )


__all__ = ['CorrelationSnapshot', 'capture_snapshot']
