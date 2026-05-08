"""Database layer typed errors.

All Database-specific errors inherit from ``CrossCuttingError`` (Phase 1)
so the global error-handling pyramid works (top-level `except CrossCuttingError`
catches every horizontal-layer error family with a single clause).

Source-of-Truth:
- ``layers/02_database/future/01_*.md §7`` (per-Repository failure modes).
- ``layers/02_database/future/01_*.md §14`` (Error / Failure / Recovery Blueprint).
- Phase 4 Decisions Log D-18 (CrossCuttingError inheritance pattern).
"""

from __future__ import annotations

from shared_primitives.contracts import CrossCuttingError


class DatabaseError(CrossCuttingError):
    """Root for every Database typed error."""


# ─────────────────────────────────────────────────────────────────────────────
# Connection / Engine (§6)
# ─────────────────────────────────────────────────────────────────────────────


class DatabaseNotInitializedError(DatabaseError):
    """Raised when a Repository / TransactionContext is used before bootstrap."""


class DatabaseAlreadyInitializedError(DatabaseError):
    """Raised when ``DatabaseEngine.initialize`` invoked twice."""


class ConnectionPoolExhaustedError(DatabaseError):
    """Raised when pool cannot lease a connection within the timeout budget."""


class AlembicVersionMismatchError(DatabaseError):
    """Raised at boot when alembic_version row does not match expected head.

    Per Blueprint §6.3 / §6.5: validate-only check; mismatch → fail-loud.
    """


# ─────────────────────────────────────────────────────────────────────────────
# Transactions (§8)
# ─────────────────────────────────────────────────────────────────────────────


class TransactionError(DatabaseError):
    """Root for every transaction-related typed error."""


class TransactionAlreadyEnteredError(TransactionError):
    """Raised when a TransactionContext is used twice or re-entered illegally."""


class TransactionNotActiveError(TransactionError):
    """Raised when a Repository expects an active transaction but none exists."""


class SerializationFailureError(TransactionError):
    """Raised on PostgreSQL ``40001`` serialization failure (caller may retry).

    Per Blueprint §8.8: Database does NOT retry transparently — caller decides.
    """


class CommitHookError(TransactionError):
    """Raised when a post-commit hook callback raises.

    Per Architecture §12.1.2: hook failures do NOT roll back already-committed
    business state; they are logged and surfaced as this typed error.
    """


# ─────────────────────────────────────────────────────────────────────────────
# OCC + Atomicity invariants (§7 + §8)
# ─────────────────────────────────────────────────────────────────────────────


class OptimisticLockError(DatabaseError):
    """Raised on OCC version mismatch — lost-update prevented.

    Per Architecture §5 row 7 + Blueprint §8.4.
    """


class BatchAtomicityError(DatabaseError):
    """Raised on F-011 mark_notified_batch rowcount mismatch — whole batch rolled back."""


class ScopeViolationError(DatabaseError):
    """Raised on cross-scope access attempt — per-workspace isolation enforced."""


class ConstraintViolationError(DatabaseError):
    """Raised on FK / NOT NULL / CHECK violation."""


class ForeignKeyViolationError(ConstraintViolationError):
    """Raised on FK violation (e.g., status_id references non-existent status)."""


class UniqueViolationError(ConstraintViolationError):
    """Raised on UNIQUE constraint violation."""


# ─────────────────────────────────────────────────────────────────────────────
# Audit (§9)
# ─────────────────────────────────────────────────────────────────────────────


class AuditError(DatabaseError):
    """Root for audit-related typed errors."""


class MissingAuditContextError(AuditError):
    """Raised when an audit-bearing Repository write receives no AuditContext.

    Per Architecture §12.1.8 fail-close requirement — no silent default fallback.
    """


class AuditWriteError(AuditError):
    """Raised when history_log INSERT fails — caller's transaction rolls back.

    Per Blueprint §9.2: audit failure → whole transaction rollback (BUG-02/03).
    """


# ─────────────────────────────────────────────────────────────────────────────
# Dynamic fields (§10)
# ─────────────────────────────────────────────────────────────────────────────


class DynamicFieldError(DatabaseError):
    """Root for dynamic-field typed errors."""


class MetadataConflictError(DynamicFieldError):
    """Raised on column_meta generation mismatch — F-017 atomic snapshot guard."""


class InvalidFieldDefinitionError(DynamicFieldError):
    """Raised on column_meta validation failure (bad data_type, malformed rules)."""


class EssentialRoleConflictError(DynamicFieldError):
    """Raised on essential-role assignment conflict."""


# ─────────────────────────────────────────────────────────────────────────────
# Settings storage (§7.4)
# ─────────────────────────────────────────────────────────────────────────────


class SettingKeyNotFoundError(DatabaseError):
    """Raised on get of a setting key that has never been written.

    Per Blueprint §7.4 line 527: caller checks (Configuration provides DEFAULTS).
    """


# ─────────────────────────────────────────────────────────────────────────────
# Repository entity (§7)
# ─────────────────────────────────────────────────────────────────────────────


class CaseNotFoundError(DatabaseError):
    """Raised when a Case lookup by id returns no row."""


class StatusNotFoundError(DatabaseError):
    """Raised when a Status lookup by id returns no row."""


class TombstoneRestoreOutsideWindowError(DatabaseError):
    """Raised when restore() invoked on a case past retention window."""


# ─────────────────────────────────────────────────────────────────────────────
# Migration (§13)
# ─────────────────────────────────────────────────────────────────────────────


class MigrationError(DatabaseError):
    """Root for migration-related typed errors."""


class PreMigrationBackupMissingError(MigrationError):
    """Raised when pre-migration backup hook cannot find a backup."""


# ─────────────────────────────────────────────────────────────────────────────
# Search (§11)
# ─────────────────────────────────────────────────────────────────────────────


class SearchExtensionMissingError(DatabaseError):
    """Raised when pg_trgm extension is not installed (PostgreSQL).

    Per Blueprint §11.6 line 987: fail-loud, NO silent fallback.
    """


__all__ = [
    'AlembicVersionMismatchError',
    'AuditError',
    'AuditWriteError',
    'BatchAtomicityError',
    'CaseNotFoundError',
    'CommitHookError',
    'ConnectionPoolExhaustedError',
    'ConstraintViolationError',
    'DatabaseAlreadyInitializedError',
    'DatabaseError',
    'DatabaseNotInitializedError',
    'DynamicFieldError',
    'EssentialRoleConflictError',
    'ForeignKeyViolationError',
    'InvalidFieldDefinitionError',
    'MetadataConflictError',
    'MigrationError',
    'MissingAuditContextError',
    'OptimisticLockError',
    'PreMigrationBackupMissingError',
    'ScopeViolationError',
    'SearchExtensionMissingError',
    'SerializationFailureError',
    'SettingKeyNotFoundError',
    'StatusNotFoundError',
    'TombstoneRestoreOutsideWindowError',
    'TransactionAlreadyEnteredError',
    'TransactionError',
    'TransactionNotActiveError',
    'UniqueViolationError',
]
