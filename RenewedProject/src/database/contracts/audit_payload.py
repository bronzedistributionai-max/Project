"""``AuditPayload`` — frozen DTO carrying the audit row data.

Per Blueprint §9.1 + §9.3 — caller (Application Service) builds an
``AuditPayload`` from the business operation and passes it into
``with_audit(...)``. The payload combines:

- ``audit_ctx`` (Phase 2 ``AuditContext`` — actor / actor_kind / ip / scope /
  correlation_id / request_id).
- ``change_type`` (closed-list enum — INSERT / UPDATE / SOFT_DELETE / etc.).
- ``case_id`` + ``case_id_snapshot`` (denormalized for hard-delete survival).
- ``field_name`` / ``old_value`` / ``new_value`` (per-field changes).
- ``payload`` (free-form structured payload for batch / multi-field events).

The frozen dataclass keeps the audit row immutable from caller's perspective.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from configuration.identity import AuditContext
from database.schema.enums import ChangeType


@dataclass(frozen=True, slots=True)
class AuditPayload:
    """Immutable audit-row payload.

    Args:
        audit_ctx: Phase 2 AuditContext with actor + scope + ip + correlation.
        change_type: Closed-list enum (INSERT / UPDATE / SOFT_DELETE / etc.).
        case_id: ID of the case being mutated. None for non-case operations.
        case_id_snapshot: Snapshot value (denormalized to survive hard-delete).
        field_name: Optional — the specific field changed (UPDATE rows).
        old_value: Pre-change value (TEXT serialization).
        new_value: Post-change value (TEXT serialization).
        payload: Free-form structured payload for batch events.
    """

    audit_ctx: AuditContext
    change_type: ChangeType
    case_id: int | None
    case_id_snapshot: int
    field_name: str | None = None
    old_value: str | None = None
    new_value: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)


__all__ = ['AuditPayload']
