"""``SentryAdapter`` — Sentry SDK adapter with 10-state machine + lazy init.

Per F16 baseline + manifest_closures/03_sentry_closure + Logging Blueprint
§16 + Phase 3 D-05 (lazy init) + D-06 (10-state machine).

CRITICAL invariants:
- NO module-level ``sentry_sdk.init()`` call (F16 line 52).
- ``before_send=redactor.scrub_event`` mandatory (F16 + Manifest §5).
- ``sentry_sdk`` import is lazy (deferred to ``start()``) so tests can
  skip Sentry entirely via dependency injection.

The adapter is constructed by the Lifecycle composition root with the
resolved DSN (``SecretValue`` from Phase 2 ``SecretProvider``) + the
shared ``Redactor``. Role-gating happens at the construction level
(Standalone profile → ``DISABLED_BY_ROLE``).
"""

from __future__ import annotations

import threading
from types import TracebackType
from typing import TYPE_CHECKING, Any

from logging_diagnostics.errors import (
    SentryAdapterError,
    SentryDsnInvalidError,
)
from logging_diagnostics.external.sentry_state import SentryState
from logging_diagnostics.redaction.redactor import Redactor

if TYPE_CHECKING:  # avoid runtime dependency on sentry_sdk
    pass


def _is_dsn_well_formed(dsn: str) -> bool:
    """Lightweight DSN syntax check (Sentry validates more thoroughly).

    A DSN looks like ``https://<key>@<host>/<project>``.
    """
    if not dsn or '://' not in dsn:
        return False
    try:
        scheme, rest = dsn.split('://', 1)
    except ValueError:
        return False
    if scheme.lower() not in {'http', 'https'}:
        return False
    if '@' not in rest or '/' not in rest:
        return False
    return True


class SentryAdapter:
    """Sentry SDK adapter with 10-state lifecycle.

    Args:
        dsn: Plaintext DSN string. ``None`` ⇒ ``READY`` (intentionally off).
        redactor: Mandatory — used as ``before_send`` callback.
        role_disabled: If True, transition immediately to
            ``DISABLED_BY_ROLE`` regardless of DSN.
        environment: Optional Sentry environment label.
        release: Optional release version string.
        user_id_hashed: Optional pre-hashed user ID (per F-27 + per-install salt).
    """

    def __init__(
        self,
        dsn: str | None,
        redactor: Redactor,
        *,
        role_disabled: bool = False,
        environment: str | None = None,
        release: str | None = None,
        user_id_hashed: str | None = None,
    ) -> None:
        self._dsn = dsn
        self._redactor = redactor
        self._role_disabled = role_disabled
        self._environment = environment
        self._release = release
        self._user_id_hashed = user_id_hashed
        self._state = SentryState.UNINITIALIZED
        self._lock = threading.RLock()
        # Lazy-imported SDK reference; ``Any`` because sentry_sdk is optional
        # at type-check time (no stubs ship by default).
        self._sdk: Any | None = None

    # ─────────────────────────────────────────────────────────────────
    # ExternalReporter Protocol
    # ─────────────────────────────────────────────────────────────────

    @property
    def name(self) -> str:
        return 'sentry'

    @property
    def is_active(self) -> bool:
        return self.state is SentryState.ACTIVE

    @property
    def state(self) -> SentryState:
        with self._lock:
            return self._state

    def start(self) -> None:
        """Initialize the SDK with ``before_send`` scrubber bound."""
        with self._lock:
            if self._state is SentryState.ACTIVE:
                return  # idempotent
            if self._role_disabled:
                self._state = SentryState.DISABLED_BY_ROLE
                return
            if self._dsn is None or self._dsn == '':
                self._state = SentryState.READY
                return
            if not _is_dsn_well_formed(self._dsn):
                self._state = SentryState.DSN_INVALID
                raise SentryDsnInvalidError(f'Sentry DSN malformed: {self._dsn[:16]}...')
            self._state = SentryState.INITIALIZING
            try:
                import sentry_sdk

                sentry_sdk.init(
                    dsn=self._dsn,
                    before_send=self._redactor.scrub_event,  # type: ignore[arg-type]
                    environment=self._environment,
                    release=self._release,
                    # Per F16: opt-in only; do NOT enable default integrations
                    # that auto-capture HTTP traffic + logging.
                    default_integrations=False,
                    auto_enabling_integrations=False,
                )
                if self._user_id_hashed is not None:
                    sentry_sdk.set_user({'id': self._user_id_hashed})
                self._sdk = sentry_sdk
                self._state = SentryState.ACTIVE
            except Exception as exc:
                self._state = SentryState.INIT_FAILED
                raise SentryAdapterError(f'sentry_sdk.init failed: {exc}') from exc

    def stop(self, *, timeout_seconds: float = 5.0) -> None:
        """Flush + close the SDK."""
        with self._lock:
            if self._state is not SentryState.ACTIVE:
                self._state = SentryState.STOPPED
                self._sdk = None
                return
            self._state = SentryState.FLUSHING
            try:
                if self._sdk is not None:
                    self._sdk.flush(timeout=timeout_seconds)
            except Exception:
                self._state = SentryState.BACKEND_DOWN
            self._sdk = None
            self._state = SentryState.STOPPED

    # ─────────────────────────────────────────────────────────────────
    # Reporting API
    # ─────────────────────────────────────────────────────────────────

    def report_exception(
        self,
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: TracebackType | None,
    ) -> None:
        """Forward an exception triple. No-op if not ACTIVE."""
        if not self.is_active or self._sdk is None:
            return
        try:
            self._sdk.capture_exception((exc_type, exc_value, exc_tb))
        except Exception:
            pass

    def report_message(self, message: str, *, level: str = 'error') -> None:
        if not self.is_active or self._sdk is None:
            return
        try:
            scrubbed = self._redactor.scrub_message(message)
            self._sdk.capture_message(scrubbed, level=level)
        except Exception:
            pass

    def add_breadcrumb(
        self,
        category: str,
        message: str,
        *,
        data: dict[str, object] | None = None,
    ) -> None:
        if not self.is_active or self._sdk is None:
            return
        try:
            scrubbed_msg = self._redactor.scrub_message(message)
            scrubbed_data = self._redactor.scrub_payload(dict(data) if data else None)
            self._sdk.add_breadcrumb(
                category=category,
                message=scrubbed_msg,
                data=scrubbed_data,
            )
        except Exception:
            pass


__all__ = ['SentryAdapter']
