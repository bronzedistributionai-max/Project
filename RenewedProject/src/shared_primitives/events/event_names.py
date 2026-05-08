"""Closed-list event-name constants (canonical symbolic-constants module).

Per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §7.4.1`:
adding / removing / renaming any constant requires architecture amendment +
Manifest update + ``EventDefinition`` entry in ``event_registry.py``.

This module is THE only place in the codebase where the raw event-name
string literals appear. Every publisher and every subscriber imports
``EventNames`` and references the constant; the static check at
``tests/static/primitives/test_no_raw_event_strings.py`` enforces this
in later phases.

Allow-list (closed):
- This file (``event_names.py``) — the canonical home.
- (Phase 1: no compatibility shim per II-07 — ``legacy_event_bus_adapter.py``
  is N/A in the rewrite.)
"""

from __future__ import annotations


class EventNames:
    """Closed-list event-name constants.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §7.4.1``.
    """

    # ------------------------------------------------------------------ #
    # Cases (owner: Services & Jobs / Application Service via Database
    # post-commit)
    # ------------------------------------------------------------------ #
    CASES_ADDED = 'cases.added'
    CASES_UPDATED = 'cases.updated'
    CASES_RESTORED = 'cases.restored'
    CASES_SOFT_DELETED = 'cases.soft_deleted'
    CASES_PURGED = 'cases.purged'

    # ------------------------------------------------------------------ #
    # Import (owner: Services & Jobs ImportApplicationService)
    # ------------------------------------------------------------------ #
    IMPORT_STARTED = 'import.started'
    IMPORT_COMPLETED = 'import.completed'
    IMPORT_FAILED = 'import.failed'
    IMPORT_CANCELLED = 'import.cancelled'

    # ------------------------------------------------------------------ #
    # Export (owner: Services & Jobs ExportApplicationService)
    # ------------------------------------------------------------------ #
    EXPORT_STARTED = 'export.started'
    EXPORT_COMPLETED = 'export.completed'
    EXPORT_FAILED = 'export.failed'
    EXPORT_CANCELLED = 'export.cancelled'

    # ------------------------------------------------------------------ #
    # Jobs (owner: Services & Jobs WorkerPool)
    # ------------------------------------------------------------------ #
    JOB_STARTED = 'job.started'
    JOB_PROGRESS = 'job.progress'
    JOB_COMPLETED = 'job.completed'
    JOB_FAILED = 'job.failed'
    JOB_CANCELLED = 'job.cancelled'

    # ------------------------------------------------------------------ #
    # Notifications (owner: Services & Jobs NotificationCycleService)
    # ------------------------------------------------------------------ #
    NOTIFICATION_CYCLE_STARTED = 'notification.cycle.started'
    NOTIFICATION_CYCLE_COMPLETED = 'notification.cycle.completed'  # Phase 6 D-09
    NOTIFICATION_DISPATCH_COMPLETED = 'notification.dispatch.completed'
    NOTIFICATION_DISPATCH_FAILED = 'notification.dispatch.failed'
    NOTIFICATION_DISPLAY_REQUESTED = 'notification.display_requested'
    NOTIFICATION_SUPPRESSED = 'notification.suppressed'  # Phase 6 D-09

    # ------------------------------------------------------------------ #
    # Dead-letter (owner: Services & Jobs DeadLetterService)
    # ------------------------------------------------------------------ #
    DEAD_LETTER_ADDED = 'dead_letter.added'
    DEAD_LETTER_DELIVERED = 'dead_letter.delivered'
    DEAD_LETTER_RETRY_SCHEDULED = 'dead_letter.retry_scheduled'
    DEAD_LETTER_DISPOSED = 'dead_letter.disposed'  # Phase 6 D-09 — operator disposition action

    # ------------------------------------------------------------------ #
    # Settings (owner: Configuration & Identity)
    # ------------------------------------------------------------------ #
    SETTINGS_CHANGED = 'settings.changed'

    # ------------------------------------------------------------------ #
    # Token / auth (owner: Communication / Identity)
    # ------------------------------------------------------------------ #
    TOKEN_ROTATED = 'token.rotated'

    # ------------------------------------------------------------------ #
    # Communication (owner: Communication ApiClient + EventStreamClient)
    # Per §7.4.1 Batch 19H clarification: these REPLACE the legacy
    # uppercase 'RPC_DISABLED' / 'RPC_ENABLED' identifiers.
    # ------------------------------------------------------------------ #
    COMMUNICATION_CONNECTION_LOST = 'communication.connection.lost'
    COMMUNICATION_CONNECTION_RESTORED = 'communication.connection.restored'
    COMMUNICATION_CERT_MISMATCH = 'communication.cert.mismatch'
    COMMUNICATION_NON_LOOPBACK_HTTP_ATTEMPT = 'communication.non_loopback_http_attempt'

    # ------------------------------------------------------------------ #
    # Full resync (owner: Communication)
    # ------------------------------------------------------------------ #
    FULL_RESYNC_REQUESTED = 'full_resync_requested'

    # ------------------------------------------------------------------ #
    # Database health (owner: Database)
    # ------------------------------------------------------------------ #
    DB_HEALTH_DEGRADED = 'db.health_degraded'
    DB_HEALTH_RESTORED = 'db.health_restored'

    # ------------------------------------------------------------------ #
    # Audit (owner: Database — per Manifest §4.1)
    # AUDIT_LOG_FAILURE: Semantic A only (BUG-06 audit-write threshold);
    # orphan reconciliation now uses MAINTENANCE_ORPHAN_RECONCILIATION_FAILED
    # per Batch 19F semantic split.
    # ------------------------------------------------------------------ #
    AUDIT_WRITE_FAILED = 'audit.write_failed'
    AUDIT_WRITE_SUCCEEDED = 'audit.write_succeeded'
    AUDIT_LOG_FAILURE = 'audit_log.failure'
    AUDIT_CLEANUP_SKIPPED = 'audit.cleanup_skipped'
    AUDIT_CLEANUP_COMPLETED = 'audit.cleanup_completed'

    # ------------------------------------------------------------------ #
    # Maintenance / orphan reconciliation (owner: Services & Jobs /
    # MaintenanceService — Batch 19F split)
    # ------------------------------------------------------------------ #
    MAINTENANCE_ORPHAN_RECONCILIATION_FAILED = 'maintenance.orphan_reconciliation_failed'

    # ------------------------------------------------------------------ #
    # Change log (owner: Database storage + Communication orchestration —
    # per Manifest §4.7)
    # ------------------------------------------------------------------ #
    CHANGE_LOG_INVARIANT_VIOLATION = 'change_log.invariant_violation'
    CHANGE_LOG_DELIVERY_FAILED = 'change_log.delivery_failed'
    CHANGE_LOG_PERSISTENCE_FAILED = 'change_log.persistence_failed'

    # ------------------------------------------------------------------ #
    # Reliability (owner: Cross-Cutting Reliability primitive)
    # ------------------------------------------------------------------ #
    CIRCUIT_BREAKER_OPENED = 'circuit_breaker.opened'
    CIRCUIT_BREAKER_CLOSED = 'circuit_breaker.closed'
    CIRCUIT_BREAKER_HALF_OPEN = 'circuit_breaker.half_open'
    RETRY_ATTEMPT = 'retry.attempt'
    RETRY_EXHAUSTED = 'retry.exhausted'
    RETRY_BUDGET_EXHAUSTED = 'retry.budget.exhausted'
    TIMEOUT_EXHAUSTED = 'timeout.exhausted'
    NESTED_RETRY_DETECTED = 'nested_retry.detected'
    FAILURE_CLASSIFIED_PERMANENT = 'failure.classified.permanent'
    FAILURE_CLASSIFIED_TRANSIENT = 'failure.classified.transient'

    # ------------------------------------------------------------------ #
    # Backup / DR (owners per Manifest §4.14)
    # ------------------------------------------------------------------ #
    BACKUP_STARTED = 'backup.started'  # Phase 6 D-09
    BACKUP_CREATED = 'backup.created'
    BACKUP_FAILED = 'backup.failed'
    DR_DRILL_STARTED = 'dr_drill.started'  # Phase 6 D-09
    DR_DRILL_COMPLETED = 'dr_drill.completed'
    DR_DRILL_FAILED = 'dr_drill.failed'
    DR_DRILL_NO_BACKUP = 'dr_drill.no_backup'
    DELETIONS_PURGED = 'deletions.purged'
    MIDNIGHT_RESET_REQUESTED = 'midnight_reset.requested'  # Phase 6 D-09 — BL §9.7 daily dedup

    # ------------------------------------------------------------------ #
    # Lifecycle (owner: Lifecycle)
    # ------------------------------------------------------------------ #
    LIFECYCLE_BOOT_STARTED = 'lifecycle.boot.started'
    LIFECYCLE_BOOT_COMPLETED = 'lifecycle.boot.completed'
    LIFECYCLE_PHASE_STARTED = 'lifecycle.phase.started'
    LIFECYCLE_PHASE_COMPLETED = 'lifecycle.phase.completed'
    LIFECYCLE_PHASE_FAILED = 'lifecycle.phase.failed'
    LIFECYCLE_SHUTDOWN_STARTED = 'lifecycle.shutdown.started'
    LIFECYCLE_SHUTDOWN_PHASE_COMPLETED = 'lifecycle.shutdown.phase.completed'
    LIFECYCLE_SHUTDOWN_COMPLETED = 'lifecycle.shutdown.completed'
    LIFECYCLE_SHUTDOWN_TIMEOUT = 'lifecycle.shutdown.timeout'
    LIFECYCLE_READINESS_CHANGED = 'lifecycle.readiness.changed'
    LIFECYCLE_STARTUP_FAILED = 'lifecycle.startup_failed'
    LIFECYCLE_SIGNAL_RECEIVED = 'lifecycle.signal.received'
    LIFECYCLE_READINESS_GATE_REJECTED = 'lifecycle.readiness_gate.rejected'
    LIFECYCLE_COMPONENT_START = 'lifecycle.component.start'
    LIFECYCLE_COMPONENT_STOP = 'lifecycle.component.stop'
    LIFECYCLE_COMPONENT_FAILED = 'lifecycle.component.failed'

    # ------------------------------------------------------------------ #
    # Security (owner: Communication / Identity / Configuration / Services
    # per event)
    # ------------------------------------------------------------------ #
    SECURITY_AUTH_FAILED = 'security.auth.failed'
    SECURITY_AUTHZ_DENIED = 'security.authz.denied'
    SECURITY_TOKEN_ROTATED = 'security.token.rotated'
    SECURITY_TOKEN_REVOKED = 'security.token.revoked'
    SECURITY_CERT_MISMATCH = 'security.cert.mismatch'
    SECURITY_PAIRING_FAILED = 'security.pairing.failed'
    SECURITY_RATE_LIMIT_HIT = 'security.rate_limit.hit'
    SECURITY_BODY_TOO_LARGE = 'security.body.too_large'
    SECURITY_PATH_TRAVERSAL_REJECTED = 'security.path.traversal_rejected'
    SECURITY_DIAGNOSTIC_ACCESS_DENIED = 'security.diagnostic.access_denied'
    SECURITY_ADMIN_ACTION = 'security.admin.action'
    SECURITY_SUSPICIOUS_PAYLOAD = 'security.suspicious_payload'
    SECURITY_TOKEN_REFRESH_EXHAUSTED = 'security.token.refresh.exhausted'

    # ------------------------------------------------------------------ #
    # Eventing observability (owner: Cross-Cutting Eventing self)
    # ------------------------------------------------------------------ #
    EVENTING_SUBSCRIBER_FAILED = 'eventing.subscriber.failed'
    EVENTING_SLOW_SUBSCRIBER = 'eventing.slow_subscriber'
    METRICS_SNAPSHOT_FAILED = 'metrics.snapshot.failed'

    # ------------------------------------------------------------------ #
    # Heartbeat (per Manifest §4.3 split)
    # ------------------------------------------------------------------ #
    HEARTBEAT_TRIGGERED = 'heartbeat.triggered'
