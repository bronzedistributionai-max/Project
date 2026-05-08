"""``FailureClassifier`` Protocol + ``FailureCategory`` enum + default classifier.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §13.1` (16-value enum)
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §19`.

CRITICAL invariants (RCG-001 / F-001 / F-007):
- 16-value ``FailureCategory`` enum (NOT 7-value FailureClass).
- ``AuthenticationError → AUTHENTICATION_FAILED`` with ``bypass_breaker=True``
  (Batch 10 invariant — revoked token must NOT trip breaker).
- Closed-list typed-exception → category mapping (~40 entries per §19.3).
- Classification by exception **type**, NEVER by traceback string parsing.
- Unknown exceptions default to ``FailureCategory.UNKNOWN``.
"""

from __future__ import annotations

import logging
from enum import Enum
from typing import Protocol, runtime_checkable

from shared_primitives.contracts.errors import OperationCancelledError

_LOGGER = logging.getLogger('shared_primitives.reliability.failure_classifier')


class FailureCategory(Enum):
    """Closed-list of failure categories.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §13.1``
    + ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §19.1``.
    """

    TRANSIENT_IO = 'transient_io'
    PERMANENT_IO = 'permanent_io'
    NETWORK_UNAVAILABLE = 'network_unavailable'
    SHARE_UNREACHABLE = 'share_unreachable'
    TIMEOUT = 'timeout'
    AUTHENTICATION_FAILED = 'authentication_failed'
    AUTHORIZATION_FAILED = 'authorization_failed'
    VALIDATION_ERROR = 'validation_error'
    BUSINESS_RULE_REJECTED = 'business_rule_rejected'
    DATABASE_TRANSIENT = 'database_transient'
    DATABASE_CONSTRAINT = 'database_constraint'
    SERIALIZATION_FAILURE = 'serialization_failure'
    DEADLOCK = 'deadlock'
    CONFIGURATION_INVALID = 'configuration_invalid'
    SECRET_UNAVAILABLE = 'secret_unavailable'
    UNKNOWN = 'unknown'


@runtime_checkable
class FailureClassifier(Protocol):
    """Classifies typed exceptions into ``FailureCategory``.

    Closed-list mapping. Adding a new exception type requires architecture
    amendment + Blueprint §19.3 entry + retry-policy refresh.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §19.2``.
    """

    def classify(self, exception: BaseException) -> FailureCategory:
        """Return the ``FailureCategory`` for ``exception``."""
        ...


# ---------------------------------------------------------------------- #
# Default classifier — closed-list type-name → category mapping
# ---------------------------------------------------------------------- #

# We map by *typed-exception class name* rather than `isinstance` because
# the Cross-Cutting primitive layer has no business importing every layer's
# typed-error classes (Architecture Rules §3 forbidden direct calls).
# The mapping is the canonical truth; new typed errors register their
# class name + category at their own layer's bootstrap.
#
# A few stdlib types are mapped by `isinstance` because they're always available:
# OSError / PermissionError / KeyboardInterrupt / TimeoutError.

_TYPE_NAME_MAPPING: dict[str, FailureCategory] = {
    # ---- Communication ----
    'CommunicationUnavailableError': FailureCategory.NETWORK_UNAVAILABLE,
    'RateLimitExceededError': FailureCategory.TRANSIENT_IO,
    'AuthenticationError': FailureCategory.AUTHENTICATION_FAILED,
    'UNCAuthenticationError': FailureCategory.AUTHENTICATION_FAILED,
    'AuthorizationDeniedError': FailureCategory.AUTHORIZATION_FAILED,
    'CertificateMismatchError': FailureCategory.UNKNOWN,
    'JsonPathologyError': FailureCategory.VALIDATION_ERROR,
    'BodyTooLargeError': FailureCategory.VALIDATION_ERROR,
    'EpochMismatchError': FailureCategory.UNKNOWN,
    'PortBindFailureError': FailureCategory.CONFIGURATION_INVALID,
    'ServerInitError': FailureCategory.UNKNOWN,
    'ServerStartingError': FailureCategory.UNKNOWN,
    # ---- Reliability ----
    'TimeoutExhaustedError': FailureCategory.TIMEOUT,
    'RetryBudgetExhaustedError': FailureCategory.UNKNOWN,
    'CircuitOpenError': FailureCategory.UNKNOWN,
    # ---- Database ----
    'DatabaseUnavailableError': FailureCategory.DATABASE_TRANSIENT,
    'VersionConflictError': FailureCategory.DATABASE_CONSTRAINT,
    'StaleSnapshotError': FailureCategory.DATABASE_CONSTRAINT,
    'SchemaMismatchError': FailureCategory.CONFIGURATION_INVALID,
    # ---- Application Service / domain ----
    'CaseNotFoundError': FailureCategory.BUSINESS_RULE_REJECTED,
    'RestoreWindowExpiredError': FailureCategory.BUSINESS_RULE_REJECTED,
    'BackupRequiredError': FailureCategory.BUSINESS_RULE_REJECTED,
    'ImportFailedError': FailureCategory.VALIDATION_ERROR,
    'ServiceInputInvalidError': FailureCategory.VALIDATION_ERROR,
    'JobNotFoundError': FailureCategory.BUSINESS_RULE_REJECTED,
    # ---- Services / file system ----
    'ShareUnreachableError': FailureCategory.SHARE_UNREACHABLE,
    'ShareNotFoundError': FailureCategory.PERMANENT_IO,
    # ---- Logging / Configuration ----
    'LoggingSetupError': FailureCategory.CONFIGURATION_INVALID,
    'ConfigurationCorruptError': FailureCategory.CONFIGURATION_INVALID,
    'RoleResolutionError': FailureCategory.CONFIGURATION_INVALID,
    'SecretLoadError': FailureCategory.SECRET_UNAVAILABLE,
    # ---- Cross-Cutting ----
    'EventingInitError': FailureCategory.CONFIGURATION_INVALID,
    'ReliabilityInitError': FailureCategory.CONFIGURATION_INVALID,
    # ---- Business Logic ----
    'ValidationError': FailureCategory.VALIDATION_ERROR,
    'BusinessRuleError': FailureCategory.BUSINESS_RULE_REJECTED,
}


# ``OSError`` winerror codes that are known-transient SMB / Windows transient
# states (preserves Architecture §13.1 SMB retry assumption).
# Reference: Microsoft "System Error Codes" reference; values verified in
# Snake.md + Issue 016 / Architecture §12.1 SMB_FILE_OPERATION_RETRY notes.
_TRANSIENT_WINERROR_CODES: frozenset[int] = frozenset(
    {
        59,  # ERROR_UNEXP_NET_ERR
        64,  # ERROR_NETNAME_DELETED
        67,  # ERROR_BAD_NET_NAME
        51,  # ERROR_REM_NOT_LIST
        52,  # ERROR_DUP_NAME
        53,  # ERROR_BAD_NETPATH
        54,  # ERROR_NETWORK_BUSY
        55,  # ERROR_DEV_NOT_EXIST
        58,  # ERROR_BAD_NET_RESP
        65,  # ERROR_NETWORK_ACCESS_DENIED (treated transient under SMB_FILE_OPERATION_RETRY)
        70,  # ERROR_REMOTE_ARITHMETIC
        71,  # ERROR_NO_NETWORK_TO_PRINTER
        85,  # ERROR_ALREADY_ASSIGNED
        121,  # ERROR_SEM_TIMEOUT
        232,  # ERROR_NO_DATA (broken pipe)
        1231,  # ERROR_NETWORK_UNREACHABLE
        1232,  # ERROR_HOST_UNREACHABLE
    }
)


# ``sqlite3.OperationalError`` message substrings indicating transient
# DB state (per §19.3 row "sqlite3.OperationalError ('database is locked')").
_SQLITE_TRANSIENT_SUBSTRINGS: tuple[str, ...] = (
    'database is locked',
    'database is busy',
    'FTS5',
)


class DefaultFailureClassifier:
    """Default classifier consuming the closed-list mapping.

    Layers MAY register additional typed-error → category bindings via
    ``register_type_mapping`` at their bootstrap. The mapping is closed
    in production: an attempt to register an existing class name with a
    different category raises a typed exception (preserves the canonical
    invariant).

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §19.3-§19.4``.
    """

    def __init__(self) -> None:
        # Copy the module-level mapping so per-instance customization (e.g.
        # in tests) doesn't leak across instances.
        self._mapping: dict[str, FailureCategory] = dict(_TYPE_NAME_MAPPING)

    def register_type_mapping(self, type_name: str, category: FailureCategory) -> None:
        """Register an additional typed-error class name → category binding.

        Raises:
            ValueError: ``type_name`` already mapped to a different category.
        """
        existing = self._mapping.get(type_name)
        if existing is not None and existing is not category:
            raise ValueError(
                f'FailureClassifier: {type_name!r} already mapped to '
                f'{existing.value!r}; cannot rebind to {category.value!r}'
            )
        self._mapping[type_name] = category

    def classify(self, exception: BaseException) -> FailureCategory:
        """Classify ``exception`` into a ``FailureCategory``."""
        # ---- Cooperative cancellation + KeyboardInterrupt → UNKNOWN (terminal user-cancel) ----
        if isinstance(exception, OperationCancelledError):
            return FailureCategory.UNKNOWN
        if isinstance(exception, KeyboardInterrupt):
            return FailureCategory.UNKNOWN

        # ---- Stdlib TimeoutError (often raised by socket / asyncio) ----
        if isinstance(exception, TimeoutError):
            return FailureCategory.TIMEOUT

        # ---- Walk the MRO for class-name match ----
        for base in type(exception).__mro__:
            mapped = self._mapping.get(base.__name__)
            if mapped is not None:
                return mapped

        # ---- Stdlib OSError / PermissionError ----
        if isinstance(exception, PermissionError):
            return FailureCategory.TRANSIENT_IO

        if isinstance(exception, OSError):
            winerror = getattr(exception, 'winerror', None)
            if winerror is not None and winerror in _TRANSIENT_WINERROR_CODES:
                return FailureCategory.TRANSIENT_IO
            return FailureCategory.PERMANENT_IO

        # ---- sqlite3 errors via class-name lookup (no isinstance to avoid
        # importing sqlite3 unconditionally) ----
        cls_name = type(exception).__name__
        if cls_name == 'OperationalError':
            message = str(exception)
            if any(sub in message for sub in _SQLITE_TRANSIENT_SUBSTRINGS):
                return FailureCategory.DATABASE_TRANSIENT
            return FailureCategory.UNKNOWN
        if cls_name == 'IntegrityError':
            return FailureCategory.DATABASE_CONSTRAINT

        # ---- Default: UNKNOWN with WARN log (per §19.4) ----
        _LOGGER.warning(
            'failure.unclassified exception_class=%s (maps to FailureCategory.UNKNOWN)',
            type(exception).__name__,
        )
        return FailureCategory.UNKNOWN
