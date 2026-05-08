"""``DiagnosticCollector`` Protocol + ``CollectorResult`` data carrier.

Per Logging Blueprint §12 + Phase 3 D-08 (Logging declares Protocol;
collectors live in Logging or in the layers that own the data).

A collector probes an aspect of system state (database connection pool
size, pending email queue depth, scheduler heartbeat lag, etc.) and
returns a structured ``CollectorResult`` consumable by the
``DiagnosticPayloadBuilder``.

Collectors MUST be:
- **Idempotent** — can be invoked multiple times in quick succession.
- **Side-effect-free** — read-only probes; never mutate state.
- **Bounded** — return within a hard timeout (caller-enforced).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class CollectorResult:
    """Output of a single collector probe.

    Args:
        name: Stable collector name (matches ``DiagnosticCollector.name``).
        ok: True if probe succeeded; False if it raised or timed out.
        data: Structured payload (already redactor-scrubbed by collector).
        error: Optional error message string when ``ok=False``.
    """

    name: str
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@runtime_checkable
class DiagnosticCollector(Protocol):
    """Single-probe collector contract."""

    @property
    def name(self) -> str:
        """Stable identifier (e.g. ``'database.pool'`` / ``'communication.queue'``)."""
        ...

    def collect(self) -> CollectorResult:
        """Run the probe + return a result.

        MUST NOT raise — wrap exceptions into ``CollectorResult(ok=False, error=...)``.
        """
        ...


__all__ = ['CollectorResult', 'DiagnosticCollector']
