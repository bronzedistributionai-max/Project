"""``observers/`` — cross-cutting EventSubscriberRegistry + concrete subscribers.

Per Logging Blueprint §17-§24 + Phase 3 D-08 (Logging declares + registers;
Lifecycle Phase 9 wires).

Subscribers (in declaration order):
- ``AuditFailureSubscriber``       — Step 14 (BUG-06).
- ``OrphanReconciliationSubscriber`` — Step 14 (Batch 19F).
- ``ChangeLogObserver``             — Step 14.
- ``EventingObserver``              — Step 14.
- ``ReliabilityObserver``           — Step 15.
- ``JobObserver``                   — Step 16.
- ``ImportExportObserver``          — Step 16.
- ``SecurityEventLogger``           — Step 17.
- ``DrObserver`` + ``DrDrillSummaryCollector`` — Step 18.
- ``HttpsTraceLogger``              — Step 18 (NOT a subscriber; called by Communication directly).
"""

from __future__ import annotations

from logging_diagnostics.observers.audit_failure import AuditFailureSubscriber
from logging_diagnostics.observers.change_log import ChangeLogObserver
from logging_diagnostics.observers.dr_observer import (
    DrDrillSummaryCollector,
    DrObserver,
)
from logging_diagnostics.observers.event_subscriber_registry import (
    EventSubscriberRegistry,
    LoggingSubscriberFn,
    LoggingSubscriberSpec,
)
from logging_diagnostics.observers.eventing import EventingObserver
from logging_diagnostics.observers.https_trace import HttpsTraceLogger
from logging_diagnostics.observers.import_export import ImportExportObserver
from logging_diagnostics.observers.jobs import JobObserver
from logging_diagnostics.observers.orphan_reconciliation import (
    OrphanReconciliationSubscriber,
)
from logging_diagnostics.observers.reliability import ReliabilityObserver
from logging_diagnostics.observers.security import SecurityEventLogger

__all__ = [
    'AuditFailureSubscriber',
    'ChangeLogObserver',
    'DrDrillSummaryCollector',
    'DrObserver',
    'EventSubscriberRegistry',
    'EventingObserver',
    'HttpsTraceLogger',
    'ImportExportObserver',
    'JobObserver',
    'LoggingSubscriberFn',
    'LoggingSubscriberSpec',
    'OrphanReconciliationSubscriber',
    'ReliabilityObserver',
    'SecurityEventLogger',
]
