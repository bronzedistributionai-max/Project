"""``ProgressCallback`` Protocol + ``ProgressUpdate`` typed dataclass.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` (amendment 3)
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §14`.

Why a typed dataclass:
- Raw ``dict[str, Any]`` callback signatures lose type safety AND allow
  arbitrary key drift across producers / consumers.
- ``ProgressUpdate`` enforces a closed shape every long-running operation
  must respect.
- Static check forbids raw dict callbacks (Blueprint §23.1).

Throttling:
- Throttling is a CONSUMER concern (UI ProgressMarshaller per UI future §10.5).
- The Protocol guarantees: ``final=True`` updates are ALWAYS delivered;
  intermediate updates MAY be coalesced / dropped under load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ProgressUpdate:
    """Typed progress update emitted by long-running operations.

    Attributes:
        operation_id: Stable identifier for the operation (often the job_id).
            Allows consumers to demultiplex multiple concurrent operations.
        current: Current step count (0-based). For indeterminate operations,
            this MAY be ``None``.
        total: Total step count if known. ``None`` for indeterminate operations.
        message: Human-readable status message (i18n key or formatted text).
            Logging redacts user PII at the consumer side; producers should
            avoid embedding raw user identifiers in messages.
        final: True iff this is the terminal update for the operation.
            Final updates MUST always be delivered (no throttling).

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §14``.
    """

    operation_id: str
    current: int | None
    total: int | None
    message: str
    final: bool = False


@runtime_checkable
class ProgressCallback(Protocol):
    """Typed callback for progress reporting.

    Concrete implementations live in:
    - Services & Jobs (producer side — emitted from worker loops).
    - UI compose (marshaller side — wraps the callback through ``MainThreadDispatcher``).

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §14``.
    """

    def on_progress(self, update: ProgressUpdate) -> None:
        """Receive a progress update.

        Args:
            update: The typed ``ProgressUpdate``. Implementations MUST NOT
                mutate the update (it is a frozen dataclass).

        Implementations:
        - May throttle non-final updates per UI policy.
        - MUST always deliver ``update.final == True``.
        - MUST NOT raise — exceptions are caller-isolated.
        """
        ...
