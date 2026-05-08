"""``audit/`` — Audit transaction boundary + BUG-06 atomic latch.

Per Blueprint §9 + Architecture §5 row 17 + Manifest §4.1.
"""

from __future__ import annotations

from database.audit.audit_event_publisher import AuditEventPublisher
from database.audit.audit_failure_latch import AuditFailureLatch
from database.audit.audit_payload_builder import AuditPayloadBuilder
from database.audit.audit_transaction import with_audit

__all__ = [
    'AuditEventPublisher',
    'AuditFailureLatch',
    'AuditPayloadBuilder',
    'with_audit',
]
