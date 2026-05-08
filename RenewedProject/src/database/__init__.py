"""Database layer (Layer 02).

Per `reports/roadmap/phases/phase_04_database.md` (Phase 4 core; 11 steps;
Step 9 N/A per Q-01 closure).

Sub-packages (per Blueprint §5 + Phase 4 D-01):
- ``engine/``         — DatabaseEngine + TransactionContext + IsolationLevel.
- ``schema/``         — Canonical SQLAlchemy MetaData + tables + enums.
- ``contracts/``      — Repository Protocols (Phase 4 D-06).
- ``audit/``          — with_audit boundary + BUG-06 atomic latch.
- ``repositories/``   — Repository concrete implementations.
- ``dynamic_fields/`` — JSONB validators + generation guard (F-017).
- ``search/``         — pg_trgm helpers (PostgreSQL only).
- ``migrations/``     — Alembic env + revisions.
- ``lifecycle/``      — Database initialize/dispose composition surface.

Source-of-Truth:
- `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §4.1` (audit), §4.5 (settings split),
  §5 (cross-layer invariants).
- `layers/02_database/future/00_*.md` (architecture).
- `layers/02_database/future/01_*.md §16.1` (11 build steps).

Stack (per baselines A2-A5):
- PostgreSQL 16 (server-local disk, NOT SMB).
- SQLAlchemy 2.0.36+ Core only (NO ORM/Session).
- psycopg 3.2-3.3 (binary).
- Alembic 1.14+ (manual `upgrade head`, NOT auto-startup).

Step 9 (Migration dry-run) = N/A per
`decisions/user_overrides/01_q01_no_legacy_data.md`.
"""

from __future__ import annotations

from database.audit import (
    AuditEventPublisher,
    AuditFailureLatch,
    AuditPayloadBuilder,
    with_audit,
)
from database.contracts import (
    AuditPayload,
    AuditRowDTO,
    CaseDTO,
    CaseRepositoryProtocol,
    ColumnMetaDTO,
    ColumnMetaRepositoryProtocol,
    HistoryRepositoryProtocol,
    SearchRepositoryProtocol,
    SettingDTO,
    SettingsStorageRepositoryProtocol,
    StatusDTO,
    StatusRepositoryProtocol,
)
from database.dynamic_fields import (
    validate_data_type_value,
    validate_user_fields_shape,
    with_generation_guard,
)
from database.engine import (
    CommitHookCallable,
    DatabaseEngine,
    IsolationLevel,
    PostCommitHook,
    TransactionContext,
)
from database.errors import (
    AlembicVersionMismatchError,
    AuditError,
    AuditWriteError,
    BatchAtomicityError,
    CaseNotFoundError,
    CommitHookError,
    ConnectionPoolExhaustedError,
    ConstraintViolationError,
    DatabaseAlreadyInitializedError,
    DatabaseError,
    DatabaseNotInitializedError,
    DynamicFieldError,
    EssentialRoleConflictError,
    ForeignKeyViolationError,
    InvalidFieldDefinitionError,
    MetadataConflictError,
    MigrationError,
    MissingAuditContextError,
    OptimisticLockError,
    PreMigrationBackupMissingError,
    ScopeViolationError,
    SearchExtensionMissingError,
    SerializationFailureError,
    SettingKeyNotFoundError,
    StatusNotFoundError,
    TombstoneRestoreOutsideWindowError,
    TransactionAlreadyEnteredError,
    TransactionError,
    TransactionNotActiveError,
    UniqueViolationError,
)
from database.lifecycle import DatabaseLifecycle
from database.repositories import (
    CaseRepository,
    ColumnMetaRepository,
    HistoryRepository,
    SearchRepository,
    SettingsStorageRepository,
    StatusRepository,
)
from database.schema import (
    ALL_TABLES,
    NAMING_CONVENTION,
    ActorKind,
    ChangeType,
    DataType,
    IndexStrategy,
    app_settings_table,
    cases_attachments_table,
    cases_table,
    column_meta_table,
    enum_values,
    history_log_table,
    metadata,
    status_meta_table,
)
from database.search import (
    SearchQuery,
    ensure_pg_trgm_installed,
    trigram_match,
    trigram_similarity,
)

__all__ = [
    # ---- Engine ----
    'CommitHookCallable',
    'DatabaseEngine',
    'IsolationLevel',
    'PostCommitHook',
    'TransactionContext',
    # ---- Schema ----
    'ALL_TABLES',
    'ActorKind',
    'ChangeType',
    'DataType',
    'IndexStrategy',
    'NAMING_CONVENTION',
    'app_settings_table',
    'cases_attachments_table',
    'cases_table',
    'column_meta_table',
    'enum_values',
    'history_log_table',
    'metadata',
    'status_meta_table',
    # ---- Contracts ----
    'AuditPayload',
    'AuditRowDTO',
    'CaseDTO',
    'CaseRepositoryProtocol',
    'ColumnMetaDTO',
    'ColumnMetaRepositoryProtocol',
    'HistoryRepositoryProtocol',
    'SearchRepositoryProtocol',
    'SettingDTO',
    'SettingsStorageRepositoryProtocol',
    'StatusDTO',
    'StatusRepositoryProtocol',
    # ---- Audit ----
    'AuditEventPublisher',
    'AuditFailureLatch',
    'AuditPayloadBuilder',
    'with_audit',
    # ---- Repositories ----
    'CaseRepository',
    'ColumnMetaRepository',
    'HistoryRepository',
    'SearchRepository',
    'SettingsStorageRepository',
    'StatusRepository',
    # ---- Dynamic fields ----
    'validate_data_type_value',
    'validate_user_fields_shape',
    'with_generation_guard',
    # ---- Search ----
    'SearchQuery',
    'ensure_pg_trgm_installed',
    'trigram_match',
    'trigram_similarity',
    # ---- Lifecycle ----
    'DatabaseLifecycle',
    # ---- Errors ----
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
