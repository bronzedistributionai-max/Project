"""``with_audit`` — atomic boundary for business-write + audit-row.

Per Blueprint §9.1 + §9.2 + Phase 4 D-09 + Audit Fix R-01.

Pattern (canonical post-fix):

    with engine.transaction() as tx:
        result = with_audit(
            tx,
            operation=lambda: business_repo.write(..., connection=tx.connection),
            audit_payload=builder.for_update(...),
            history_repo=history_repo,
            failure_latch=audit_latch,
        )

Guarantees:
- The ``operation`` callable receives the active ``Connection`` via
  ``tx.connection`` and uses it directly (no ``engine.begin()`` re-open).
- ``with_audit`` then calls ``history_repo.append(payload, connection=tx.connection)``
  so the audit row INSERT is part of the SAME SQL transaction.
- Audit failure → ``AuditWriteError`` propagates → outer ``with`` ROLLs BACK
  the whole transaction (BUG-02 / BUG-03 invariant).
- Business write failure → outer ``with`` rolls back; audit row never
  attempted.
- BUG-06 latch counts only audit-row INSERT failure outcomes (not
  business-write failures).

Per Audit Fix R-01: prior to this fix, ``history_repo.append`` opened a
separate ``engine.begin()`` block, breaking the atomicity guarantee on
PostgreSQL with concurrent pool connections. The fix passes ``connection``
explicitly so both INSERTs share the same SQL transaction.
"""

from __future__ import annotations

from collections.abc import Callable

from database.audit.audit_failure_latch import AuditFailureLatch
from database.contracts.audit_payload import AuditPayload
from database.contracts.history_repository import HistoryRepositoryProtocol
from database.engine.transaction_context import TransactionContext
from database.errors import AuditWriteError


def with_audit[T](
    transaction: TransactionContext,
    *,
    operation: Callable[[], T],
    audit_payload: AuditPayload,
    history_repo: HistoryRepositoryProtocol,
    failure_latch: AuditFailureLatch,
) -> T:
    """Execute ``operation`` then append audit row. Atomic via shared transaction.

    Args:
        transaction: Active ``TransactionContext`` (caller-owned). The audit
            INSERT shares ``transaction.connection`` so business-write +
            audit-row commit/rollback together.
        operation: Zero-arg callable that performs the business write
            using ``transaction.connection`` directly.
        audit_payload: Pre-built audit row data.
        history_repo: ``HistoryRepositoryProtocol`` impl.
        failure_latch: BUG-06 atomic-latch counter.

    Returns:
        Whatever the ``operation`` callable returned.

    Raises:
        AuditWriteError: audit row INSERT failed → caller's transaction
            ROLLs BACK on outer ``__exit__`` (the AuditWriteError propagates
            and triggers the ``__exit__`` rollback path). Audit-row + the
            business write committed by ``operation`` in the same transaction
            are both rolled back.
        Anything ``operation`` itself raises propagates as-is (transaction
            also rolls back).
        RuntimeError: ``transaction`` is not currently active.
    """
    if not transaction.is_active:
        raise RuntimeError(
            'with_audit requires an active TransactionContext — '
            'use `with engine.transaction() as tx: with_audit(tx, ...)`'
        )

    # 1. Run the business operation against transaction.connection. Any
    #    error propagates and the outer ``with`` rolls the transaction back.
    result = operation()

    # 2. Append the audit row through the same connection so both writes
    #    share one SQL transaction (Audit Fix R-01 — Blueprint §9.1).
    try:
        history_repo.append(audit_payload, connection=transaction.connection)
    except Exception as exc:
        # Record the failure on the BUG-06 latch BEFORE re-raising.
        # The latch publishes fine-grained observability events
        # (`audit.write_failed` / `audit_log.failure`) regardless of whether
        # the surrounding business transaction subsequently rolls back —
        # operators want to see attempted-audit failures even when the
        # business write is rolled back as a result.
        failure_latch.record_failure(reason=f'{type(exc).__name__}: {exc}')
        raise AuditWriteError(
            f'audit row write failed for case_id={audit_payload.case_id}: {exc}'
        ) from exc

    # 3. Audit succeeded — record success on the BUG-06 latch.
    failure_latch.record_success()
    return result


__all__ = ['with_audit']
