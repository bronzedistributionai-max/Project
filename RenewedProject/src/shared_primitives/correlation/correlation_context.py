"""``CorrelationContext`` frozen dataclass.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` (amendment 4)
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §20`:

- Bundles correlation_id + request_id + job_id + user_hash + scope.
- Passed EXPLICITLY through method parameters (NOT via ContextVars).
- ContextVars are allowed ONLY at Communication boundary middleware +
  Logging correlation adapter — never inside primitives.

Why explicit propagation:
- Primitives must be testable without thread-local state.
- ContextVars hide implicit dependencies; explicit parameters surface them.
- Cross-thread propagation in ContextVars requires manual `copy_context()`;
  passing ``CorrelationContext`` directly is simpler.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CorrelationContext:
    """Bundle of correlation identifiers for end-to-end traceability.

    Attributes:
        correlation_id: 32-char hex; one per logical request/job/cycle.
        request_id: 32-char hex; one per HTTP/SSE request boundary
            (``None`` outside Communication boundary).
        job_id: 32-char hex; one per Services & Jobs worker job
            (``None`` outside Services).
        user_hash: SHA-256 hex of the authenticated user identifier
            (``None`` if anonymous / system context). Logging redacts the
            raw user identifier; only this hash flows in events.
        scope: tenant / multi-tenancy scope identifier
            (``None`` for single-tenant deployments).

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §20``.
    """

    correlation_id: str
    request_id: str | None = None
    job_id: str | None = None
    user_hash: str | None = None
    scope: str | None = None
