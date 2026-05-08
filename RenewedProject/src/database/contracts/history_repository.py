"""``HistoryRepositoryProtocol`` — history_log storage contract.

Per Blueprint §7.3 + Architecture §12.1.7 + Blueprint §9.1 line 706
(`history_repo.append(..., transaction=txn)` — atomic with caller's
transaction).

Owns:
- ``append(payload, *, connection) -> id`` (atomic with caller-supplied
  ``Connection``; never opens its own transaction).
- ``find_by_case(case_id, limit, offset) -> list[AuditRow]``.
- ``find_by_scope(scope, limit, offset) -> list[AuditRow]``.
- ``purge_old(retention_days, scope) -> rowcount``.

NOT owned:
- audit/forensics SEMANTICS (Logging — Manifest §4.1).
- ``audit_log.failure`` event CONTRACT — Database publishes; Logging owns
  contract (per Blueprint §9.4).

Atomicity contract (BUG-02 / BUG-03 — Audit Fix R-01):
The caller MUST pass an active SQLAlchemy ``Connection`` from a surrounding
``TransactionContext`` so the audit row INSERT shares the same transaction
as the business write. The Protocol's signature enforces this; the concrete
``HistoryRepository.append`` never opens its own ``engine.begin()``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from database.contracts.audit_payload import AuditPayload
from database.contracts.dtos import AuditRowDTO

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection


@runtime_checkable
class HistoryRepositoryProtocol(Protocol):
    """Storage contract for the ``history_log`` table."""

    def append(self, payload: AuditPayload, *, connection: Connection) -> int:
        """Append a single audit row using the caller's ``Connection``.

        The ``connection`` parameter is the active connection from the
        surrounding ``TransactionContext`` — the audit row INSERT is part
        of the same SQL transaction as the business write. Returns the
        new audit row id.
        """
        ...

    def find_by_case(
        self,
        *,
        case_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditRowDTO]:
        """Audit history for a specific case."""
        ...

    def find_by_scope(
        self,
        *,
        scope: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditRowDTO]:
        """Audit history for an entire scope."""
        ...

    def purge_old(self, *, retention_days: int, scope: str | None = None) -> int:
        """Hard-delete audit rows older than retention. Returns rowcount."""
        ...


__all__ = ['HistoryRepositoryProtocol']
