"""``HttpsTraceLogger`` — DIAG-HTTPS removal-gate trace logger.

Per Manifest §4.15 + Logging Architecture §24.10 + TW-05 (DIAG-HTTPS
automated CI removal-gate).

This logger is intentionally a TRACE-level passthrough: it emits a
record for every HTTPS interaction observed (Communication Phase 7
calls ``HttpsTraceLogger.observe_request``). The CI removal-gate
(``diag_https_removal_gate``) tracks call-sites — when the
quarterly review concludes the diagnostic is no longer needed, every
call-site must be replaced with the retirement marker
``DIAG-HTTPS-RETIRED-<date>``.

The class is a plain methods-on-instance design (NOT a subscriber)
because Communication invokes it directly via injection, not through
the EventBus.
"""

from __future__ import annotations

from logging_diagnostics.loggers.structured import StructuredLogger
from logging_diagnostics.metrics.metric_registry import MetricRegistry


class HttpsTraceLogger:
    """Logs HTTPS request traces at TRACE level (LOG-60..LOG-62)."""

    DIAG_HTTPS_MARKER = 'DIAG-HTTPS'
    DIAG_HTTPS_RETIRED_PREFIX = 'DIAG-HTTPS-RETIRED-'

    def __init__(
        self,
        logger: StructuredLogger,
        metrics: MetricRegistry,
    ) -> None:
        self._logger = logger
        self._metrics = metrics

    def observe_request(
        self,
        endpoint: str,
        *,
        method: str,
        status_code: int | None = None,
        duration_ms: float | None = None,
    ) -> None:
        """Trace-log an HTTPS request (LOG-60)."""
        try:
            self._metrics.counter('diag_https_traces_total').increment(
                labels={'endpoint': endpoint}
            )
        except Exception:
            pass
        self._logger.trace(
            event='https.request.observed',
            message=f'{self.DIAG_HTTPS_MARKER}: {method} {endpoint} (LOG-60).',
            method=method,
            endpoint=endpoint,
            status_code=status_code,
            duration_ms=duration_ms,
        )

    def observe_handshake_failed(self, peer: str, reason: str) -> None:
        """Trace-log a TLS handshake failure (LOG-61)."""
        self._logger.warning(
            event='https.handshake.failed',
            message=f'{self.DIAG_HTTPS_MARKER}: handshake failed (LOG-61).',
            peer=peer,
            reason=reason,
        )

    def observe_certificate_check(self, peer: str, ok: bool) -> None:
        """Trace-log a TLS certificate check outcome (LOG-62)."""
        if ok:
            self._logger.trace(
                event='https.certificate.ok',
                message=f'{self.DIAG_HTTPS_MARKER}: certificate ok (LOG-62).',
                peer=peer,
            )
        else:
            self._logger.warning(
                event='https.certificate.failed',
                message=f'{self.DIAG_HTTPS_MARKER}: certificate failed (LOG-62).',
                peer=peer,
            )


__all__ = ['HttpsTraceLogger']
