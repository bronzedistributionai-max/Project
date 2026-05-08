"""F-017 generation guard helpers.

Per Blueprint §8.5 + §10.10 + Architecture §5 row 10.

Pattern (called by Application Service / import_writer in Phase 6):
    with engine.transaction() as tx:
        meta_gen = column_meta_repo.get_generation(scope=scope)
        # ... validation runs ...
        column_meta_repo.verify_generation(scope=scope, expected=meta_gen)
        # ... write proceeds ...

If a concurrent writer mutated column_meta between the snapshot and the
verify, ``verify_generation`` raises ``MetadataConflictError`` and the
transaction rolls back.

This module provides a high-level wrapper that encapsulates the pattern
to reduce boilerplate at consumer sites.
"""

from __future__ import annotations

from collections.abc import Callable

from database.contracts.column_meta_repository import ColumnMetaRepositoryProtocol
from database.errors import MetadataConflictError


def with_generation_guard[T](
    column_meta_repo: ColumnMetaRepositoryProtocol,
    *,
    scope: str,
    operation: Callable[[int], T],
) -> T:
    """Snapshot generation, run operation, verify generation unchanged.

    Args:
        column_meta_repo: Repository to snapshot + verify against.
        scope: Workspace identifier (per-scope guard).
        operation: Callable that receives the snapshot value and returns T.

    Returns:
        Whatever ``operation`` returned.

    Raises:
        MetadataConflictError: column_meta mutated between snapshot + verify.
    """
    snapshot = column_meta_repo.get_generation(scope=scope)
    result = operation(snapshot)
    # The verify call raises on mismatch — this is the F-017 guard.
    column_meta_repo.verify_generation(scope=scope, expected=snapshot)
    return result


__all__ = ['MetadataConflictError', 'with_generation_guard']
