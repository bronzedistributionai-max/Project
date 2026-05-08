"""Atomic transaction context-manager Protocol (Phase 6 Step 2).

Per Services & Jobs Implementation Blueprint §28 Step 2 + Architecture §6
+ Phase 4 ``database.engine`` (transaction boundary).

Application Services run multi-step writes inside an atomic transaction.
The Phase-9 Lifecycle composition root injects an ``AtomicTransaction``
provider; services call ``with atomic_tx() as tx: ...`` and pass the ``tx``
into individual repository calls (or rely on the engine's per-transaction
connection if the Phase 4 repositories pick up the active transaction
automatically — both patterns are accepted by this Protocol).
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Protocol, runtime_checkable


@runtime_checkable
class TransactionContext(Protocol):
    """Active transaction handle.

    Phase 4's concrete connection / engine satisfies this structurally.
    Services rarely use the handle directly — the Protocol mostly exists
    for type clarity.
    """

    def commit(self) -> None:
        """Commit the active transaction (only callable from inside the cm)."""
        ...

    def rollback(self) -> None:
        """Rollback the active transaction."""
        ...


@runtime_checkable
class AtomicTransaction(Protocol):
    """Transaction-scope provider.

    Per Services & Jobs Architecture §6 + Phase 4 transaction boundary.

    Usage (inside an Application Service)::

        with self._atomic_tx() as tx:
            new_id = self._case_repo.insert(...)
            self._case_repo.batch_update(...)
            # commit on context exit; rollback on exception

    Phase 4's ``engine.begin()`` satisfies this — it returns a
    ``Connection`` context manager that commits on exit.
    """

    def __call__(self) -> AbstractContextManager[TransactionContext]: ...


__all__ = [
    'AtomicTransaction',
    'TransactionContext',
]
