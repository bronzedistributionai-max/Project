"""``MarkerRegistry`` — closed-list of LOG-NN markers (TW-10 enforcement).

Per Logging Blueprint §27 + Phase 3 D-12 (~30 first-impl entries) + TW-10
(named markers — no raw event-name strings in observer code).

The registry is a simple frozen mapping ``code → MarkerEntry``. Observer
code references markers by *constant* (e.g. ``Markers.LOG_70``) so a
static check (Phase 3 §9 forbidden patterns) can grep for raw
``LOG-\\d+`` strings and reject any that don't appear in this registry.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from logging_diagnostics.errors import MarkerRegistryError, UnknownMarkerError


@dataclass(frozen=True, slots=True)
class MarkerEntry:
    """Single LOG-NN marker entry."""

    code: str  # e.g. 'LOG-70'
    description: str
    owner: str  # which observer / sub-package emits this marker


class _Markers:
    """Closed-list of first-impl LOG-NN markers.

    Adding a marker requires:
    1. Bumping the entry table here.
    2. Adding the matching ``LOG_NN`` class attribute.
    3. Updating Phase 3 02_decisions_log.md if the marker codifies a
       new architectural decision.
    """

    # ── Redaction layers (LOG-01..LOG-06) ─────────────────────────
    LOG_01 = 'LOG-01'  # Sink rotation cooldown active
    LOG_02 = 'LOG-02'  # Layer 1 secret pattern hit
    LOG_03 = 'LOG-03'  # Layer 2 path normalized
    LOG_04 = 'LOG-04'  # Layer 3 traceback scrubbed
    LOG_05 = 'LOG-05'  # Layer 4 free-text scrubbed
    LOG_06 = 'LOG-06'  # Layer 5 envelope key dropped

    # ── Bootstrap (LOG-10..LOG-15) ────────────────────────────────
    LOG_10 = 'LOG-10'  # LoggingBootstrap.start invoked
    LOG_11 = 'LOG-11'  # Sink registry constructed
    LOG_12 = 'LOG-12'  # JsonlFileSink opened
    LOG_13 = 'LOG-13'  # Excepthook installed (module stage)
    LOG_14 = 'LOG-14'  # Bootstrap state → READY
    LOG_15 = 'LOG-15'  # Bootstrap fail-loud (FAILED)

    # ── Excepthook (LOG-20..LOG-22) ───────────────────────────────
    LOG_20 = 'LOG-20'  # Excepthook fired (module stage)
    LOG_21 = 'LOG-21'  # Excepthook upgraded to main stage
    LOG_22 = 'LOG-22'  # Excepthook fallback to platform __excepthook__

    # ── Sentry (LOG-30..LOG-39) ───────────────────────────────────
    LOG_30 = 'LOG-30'  # SentryAdapter.start invoked
    LOG_31 = 'LOG-31'  # Sentry state → ACTIVE
    LOG_32 = 'LOG-32'  # Sentry state → READY (DSN absent)
    LOG_33 = 'LOG-33'  # Sentry state → DSN_INVALID
    LOG_34 = 'LOG-34'  # Sentry state → INIT_FAILED
    LOG_35 = 'LOG-35'  # Sentry state → DISABLED_BY_ROLE
    LOG_36 = 'LOG-36'  # Sentry state → STOPPED
    LOG_37 = 'LOG-37'  # Sentry before_send scrub applied
    LOG_38 = 'LOG-38'  # Sentry user_id hashed (F-27 salt applied)
    LOG_39 = 'LOG-39'  # Sentry breadcrumb added

    # ── Event subscribers (LOG-40..LOG-49) ────────────────────────
    LOG_40 = 'LOG-40'  # EventSubscriberRegistry attached
    LOG_41 = 'LOG-41'  # Subscriber dispatch failed
    LOG_42 = 'LOG-42'  # Slow subscriber detected
    LOG_43 = 'LOG-43'  # Subscriber released

    # ── DR observability (LOG-50..LOG-53) ─────────────────────────
    LOG_50 = 'LOG-50'  # backup.created observed
    LOG_51 = 'LOG-51'  # backup.failed observed
    LOG_52 = 'LOG-52'  # dr_drill.completed observed
    LOG_53 = 'LOG-53'  # dr_drill.failed observed

    # ── DIAG-HTTPS (LOG-60..LOG-62) ──────────────────────────────
    LOG_60 = 'LOG-60'  # https.request.observed
    LOG_61 = 'LOG-61'  # https.handshake.failed
    LOG_62 = 'LOG-62'  # https.certificate (ok / failed)

    # ── Audit observability (LOG-70..LOG-72) ─────────────────────
    LOG_70 = 'LOG-70'  # audit.write_failed observed
    LOG_71 = 'LOG-71'  # audit_log.failure (BUG-06 threshold)
    LOG_72 = 'LOG-72'  # audit.write_succeeded

    # ── Health (LOG-80..LOG-82) ──────────────────────────────────
    LOG_80 = 'LOG-80'  # HealthAssessor probe started
    LOG_81 = 'LOG-81'  # HealthAssessor probe failed
    LOG_82 = 'LOG-82'  # HealthAssessor summary computed

    # ── Metrics (LOG-90..LOG-92) ─────────────────────────────────
    LOG_90 = 'LOG-90'  # MetricRegistry.register
    LOG_91 = 'LOG-91'  # MetricRegistry.snapshot
    LOG_92 = 'LOG-92'  # OpenMetrics render started


# Public class binding (intentional ``Markers`` name vs internal ``_Markers``).
Markers = _Markers


# Closed-list ordered table (also exposed as a tuple for static checks).
FIRST_IMPL_MARKERS: tuple[MarkerEntry, ...] = (
    MarkerEntry(Markers.LOG_01, 'Sink rotation cooldown active', 'sinks.rotating_file_policy'),
    MarkerEntry(Markers.LOG_02, 'Layer 1 secret pattern hit', 'redaction.secret_patterns'),
    MarkerEntry(Markers.LOG_03, 'Layer 2 path normalized', 'redaction.path_redactor'),
    MarkerEntry(Markers.LOG_04, 'Layer 3 traceback scrubbed', 'redaction.traceback_redactor'),
    MarkerEntry(Markers.LOG_05, 'Layer 4 free-text scrubbed', 'redaction.free_text_scrubber'),
    MarkerEntry(Markers.LOG_06, 'Layer 5 envelope key dropped', 'redaction.envelope_scrubber'),
    MarkerEntry(Markers.LOG_10, 'LoggingBootstrap.start invoked', 'bootstrap.logging_bootstrap'),
    MarkerEntry(Markers.LOG_11, 'Sink registry constructed', 'sinks.sink_registry'),
    MarkerEntry(Markers.LOG_12, 'JsonlFileSink opened', 'sinks.jsonl_file_sink'),
    MarkerEntry(
        Markers.LOG_13, 'Excepthook installed (module stage)', 'bootstrap.excepthook_installer'
    ),
    MarkerEntry(Markers.LOG_14, 'Bootstrap state → READY', 'bootstrap.init_state'),
    MarkerEntry(Markers.LOG_15, 'Bootstrap fail-loud (FAILED)', 'bootstrap.fatal_handler'),
    MarkerEntry(
        Markers.LOG_20, 'Excepthook fired (module stage)', 'bootstrap.excepthook_installer'
    ),
    MarkerEntry(
        Markers.LOG_21, 'Excepthook upgraded to main stage', 'bootstrap.excepthook_installer'
    ),
    MarkerEntry(
        Markers.LOG_22,
        'Excepthook fallback to platform __excepthook__',
        'bootstrap.excepthook_installer',
    ),
    MarkerEntry(Markers.LOG_30, 'SentryAdapter.start invoked', 'external.sentry_adapter'),
    MarkerEntry(Markers.LOG_31, 'Sentry state → ACTIVE', 'external.sentry_adapter'),
    MarkerEntry(Markers.LOG_32, 'Sentry state → READY (DSN absent)', 'external.sentry_adapter'),
    MarkerEntry(Markers.LOG_33, 'Sentry state → DSN_INVALID', 'external.sentry_adapter'),
    MarkerEntry(Markers.LOG_34, 'Sentry state → INIT_FAILED', 'external.sentry_adapter'),
    MarkerEntry(Markers.LOG_35, 'Sentry state → DISABLED_BY_ROLE', 'external.sentry_adapter'),
    MarkerEntry(Markers.LOG_36, 'Sentry state → STOPPED', 'external.sentry_adapter'),
    MarkerEntry(Markers.LOG_37, 'Sentry before_send scrub applied', 'redaction.sentry_scrubber'),
    MarkerEntry(
        Markers.LOG_38, 'Sentry user_id hashed (F-27 salt applied)', 'external.sentry_adapter'
    ),
    MarkerEntry(Markers.LOG_39, 'Sentry breadcrumb added', 'external.sentry_adapter'),
    MarkerEntry(
        Markers.LOG_40, 'EventSubscriberRegistry attached', 'observers.event_subscriber_registry'
    ),
    MarkerEntry(Markers.LOG_41, 'Subscriber dispatch failed', 'observers.eventing'),
    MarkerEntry(Markers.LOG_42, 'Slow subscriber detected', 'observers.eventing'),
    MarkerEntry(Markers.LOG_43, 'Subscriber released', 'observers.event_subscriber_registry'),
    MarkerEntry(Markers.LOG_50, 'backup.created observed', 'observers.dr_observer'),
    MarkerEntry(Markers.LOG_51, 'backup.failed observed', 'observers.dr_observer'),
    MarkerEntry(Markers.LOG_52, 'dr_drill.completed observed', 'observers.dr_observer'),
    MarkerEntry(Markers.LOG_53, 'dr_drill.failed observed', 'observers.dr_observer'),
    MarkerEntry(Markers.LOG_60, 'https.request.observed', 'observers.https_trace'),
    MarkerEntry(Markers.LOG_61, 'https.handshake.failed', 'observers.https_trace'),
    MarkerEntry(Markers.LOG_62, 'https.certificate (ok / failed)', 'observers.https_trace'),
    MarkerEntry(Markers.LOG_70, 'audit.write_failed observed', 'observers.audit_failure'),
    MarkerEntry(Markers.LOG_71, 'audit_log.failure (BUG-06 threshold)', 'observers.audit_failure'),
    MarkerEntry(Markers.LOG_72, 'audit.write_succeeded', 'observers.audit_failure'),
    MarkerEntry(Markers.LOG_80, 'HealthAssessor probe started', 'health.health_assessor'),
    MarkerEntry(Markers.LOG_81, 'HealthAssessor probe failed', 'health.health_assessor'),
    MarkerEntry(Markers.LOG_82, 'HealthAssessor summary computed', 'health.health_assessor'),
    MarkerEntry(Markers.LOG_90, 'MetricRegistry.register', 'metrics.metric_registry'),
    MarkerEntry(Markers.LOG_91, 'MetricRegistry.snapshot', 'metrics.metric_registry'),
    MarkerEntry(Markers.LOG_92, 'OpenMetrics render started', 'metrics.openmetrics_renderer'),
)


class MarkerRegistry:
    """Runtime view of the closed-list marker table."""

    def __init__(self, entries: tuple[MarkerEntry, ...] = FIRST_IMPL_MARKERS) -> None:
        self._lock = threading.RLock()
        self._entries: dict[str, MarkerEntry] = {}
        for entry in entries:
            self._add(entry)

    def _add(self, entry: MarkerEntry) -> None:
        with self._lock:
            if entry.code in self._entries:
                raise MarkerRegistryError(f'duplicate marker {entry.code!r}')
            self._entries[entry.code] = entry

    def get(self, code: str) -> MarkerEntry:
        with self._lock:
            try:
                return self._entries[code]
            except KeyError as exc:
                raise UnknownMarkerError(f'unknown marker {code!r}') from exc

    def codes(self) -> list[str]:
        with self._lock:
            return sorted(self._entries.keys())

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


__all__ = [
    'FIRST_IMPL_MARKERS',
    'MarkerEntry',
    'MarkerRegistry',
    'Markers',
]
