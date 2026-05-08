"""Cross-layer Protocol contracts consumed by Services & Jobs (Phase 6 Step 2).

Per Services & Jobs Implementation Blueprint §28 Step 2 + Architecture §3
+ Cross-Cutting Architecture §19 Services row.

Services accept all cross-layer collaborators via ``typing.Protocol``
duck-typed parameters. Construction (concrete adapters) lives in Phase 9
Lifecycle composition root. This sub-package centralizes the Protocols
so each Application Service constructor signature reads cleanly.

Members:

- ``repositories`` — Phase 4 repository surface projections.
- ``database_transactions`` — atomic transaction context manager.
- ``eventing`` — ``EventPublisher`` projection (Phase 1).
- ``reliability`` — ``RetryExecutor`` / ``BreakerRegistry`` /
  ``TimeoutPolicy`` / ``FailureClassifier`` projections (Phase 1).
- ``audit`` — ``AuditPort`` projection (Phase 4).
- ``backup`` — ``BackupPort`` projection (Phase 9 / MaintenanceService).
- ``clock`` — re-export ``ClockProvider`` from BL contracts.
- ``file_safety`` — ``FileSafetyPort`` projection.
- ``notification_display`` — re-export ``NotificationDispatcher`` from
  notifications sub-package.
"""

from __future__ import annotations

from services.contracts.audit import AuditPort
from services.contracts.backup import BackupPort, BackupResult
from services.contracts.clock import ClockProvider
from services.contracts.database_transactions import (
    AtomicTransaction,
    TransactionContext,
)
from services.contracts.eventing import EventPublisher
from services.contracts.file_safety import FileSafetyPort
from services.contracts.reliability import (
    BreakerRegistry,
    CircuitBreakerHandle,
    FailureClassifier,
    RetryExecutor,
    TimeoutPolicy,
)
from services.contracts.repositories import (
    CaseRepository,
    DeadLetterRepository,
    NotificationStateRepository,
    StatusRepository,
)

__all__ = [
    'AtomicTransaction',
    'AuditPort',
    'BackupPort',
    'BackupResult',
    'BreakerRegistry',
    'CaseRepository',
    'CircuitBreakerHandle',
    'ClockProvider',
    'DeadLetterRepository',
    'EventPublisher',
    'FailureClassifier',
    'FileSafetyPort',
    'NotificationStateRepository',
    'RetryExecutor',
    'StatusRepository',
    'TimeoutPolicy',
    'TransactionContext',
]
