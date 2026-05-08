"""Logging & Diagnostics typed errors.

All Logging-specific errors inherit from ``CrossCuttingError`` (Phase 1) so
top-level handlers can catch the entire horizontal-layer error family with
a single ``except CrossCuttingError`` clause.

Source-of-Truth:
- ``layers/08_logging_and_diagnostics/future/01_*.md §6 + §13 + §16``
  (LoggingSetupError, RedactorError, SentryAdapterError, etc.).
- Phase 3 Decisions Log D-20 (CrossCuttingError inheritance pattern).
"""

from __future__ import annotations

from shared_primitives.contracts import CrossCuttingError


class LoggingError(CrossCuttingError):
    """Root for every Logging & Diagnostics typed error."""


# ─────────────────────────────────────────────────────────────────────────────
# Bootstrap / Setup (§6 + §13)
# ─────────────────────────────────────────────────────────────────────────────


class LoggingSetupError(LoggingError):
    """Raised when ``LoggingBootstrap.start()`` cannot complete.

    Per Manifest §5 logging fail-loud invariant: this error triggers the
    fatal handler (MessageBoxW + sys.exit(1)) — it MUST NOT be caught and
    silently swallowed by callers.
    """


class LoggingAlreadyStartedError(LoggingError):
    """Raised when ``LoggingBootstrap.start()`` invoked twice."""


class LoggingNotStartedError(LoggingError):
    """Raised when LoggerFactory used before bootstrap completes."""


# ─────────────────────────────────────────────────────────────────────────────
# Redaction (§11)
# ─────────────────────────────────────────────────────────────────────────────


class RedactorError(LoggingError):
    """Raised when redactor cannot scrub a record (configuration error)."""


class RedactionPatternError(RedactorError):
    """Raised when a registered regex pattern is invalid."""


# ─────────────────────────────────────────────────────────────────────────────
# Sinks (§6)
# ─────────────────────────────────────────────────────────────────────────────


class SinkWriteError(LoggingError):
    """Raised when a sink cannot write a record (transient or permanent)."""


class SinkRotationError(LoggingError):
    """Raised when sink rotation fails — non-fatal, triggers LOG-01 cooldown."""


# ─────────────────────────────────────────────────────────────────────────────
# External reporter (§16)
# ─────────────────────────────────────────────────────────────────────────────


class ExternalReporterError(LoggingError):
    """Root for external-reporter typed errors."""


class SentryAdapterError(ExternalReporterError):
    """Raised when ``SentryAdapter`` enters an invalid state transition."""


class SentryDsnInvalidError(SentryAdapterError):
    """Raised when configured DSN is malformed."""


# ─────────────────────────────────────────────────────────────────────────────
# Diagnostics (§12)
# ─────────────────────────────────────────────────────────────────────────────


class DiagnosticCollectorError(LoggingError):
    """Raised when a collector probe fails — surface in bundle but don't crash."""


class DiagnosticBundleError(LoggingError):
    """Raised when DiagnosticBundleBuilder cannot assemble a coherent bundle."""


# ─────────────────────────────────────────────────────────────────────────────
# Health (§13)
# ─────────────────────────────────────────────────────────────────────────────


class HealthCheckError(LoggingError):
    """Raised when a health check probe fails irrecoverably."""


# ─────────────────────────────────────────────────────────────────────────────
# Metrics (§14)
# ─────────────────────────────────────────────────────────────────────────────


class MetricRegistryError(LoggingError):
    """Raised on duplicate metric names or invalid spec."""


class MetricSpecInvalidError(MetricRegistryError):
    """Raised when a MetricSpec fails validation (label cardinality, type)."""


# ─────────────────────────────────────────────────────────────────────────────
# Markers (§27)
# ─────────────────────────────────────────────────────────────────────────────


class MarkerRegistryError(LoggingError):
    """Raised on duplicate or unknown LOG-NN marker references."""


class UnknownMarkerError(MarkerRegistryError):
    """Raised when an observer references a marker not in the registry."""


# ─────────────────────────────────────────────────────────────────────────────
# Subscribers (§17-§24)
# ─────────────────────────────────────────────────────────────────────────────


class SubscriberRegistryError(LoggingError):
    """Raised when EventSubscriberRegistry cannot attach to a publisher."""


__all__ = [
    'LoggingError',
    # Bootstrap
    'LoggingSetupError',
    'LoggingAlreadyStartedError',
    'LoggingNotStartedError',
    # Redaction
    'RedactorError',
    'RedactionPatternError',
    # Sinks
    'SinkWriteError',
    'SinkRotationError',
    # External
    'ExternalReporterError',
    'SentryAdapterError',
    'SentryDsnInvalidError',
    # Diagnostics
    'DiagnosticCollectorError',
    'DiagnosticBundleError',
    # Health
    'HealthCheckError',
    # Metrics
    'MetricRegistryError',
    'MetricSpecInvalidError',
    # Markers
    'MarkerRegistryError',
    'UnknownMarkerError',
    # Subscribers
    'SubscriberRegistryError',
]
