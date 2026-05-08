"""``NotificationDispatcher`` Protocol (Phase 6 Step 9).

Per Services & Jobs Implementation Blueprint §9 + Architecture §6.5.

This is the **port** contract. The concrete adapter ships in Phase 10
(UI) — it bridges to the system tray / Windows toast / sound system.
Tests use a ``ListCollectingDispatcher`` fake that conforms to this
Protocol.

Per Phase 6 D-03 forbidden patterns: services NEVER call
``tray.show_balloon(...)`` directly — they always go through this port.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from services.notifications.request_models import (
    DispatchResult,
    NotificationRequest,
    ToastRequest,
)


@runtime_checkable
class NotificationDispatcher(Protocol):
    """Port for notification dispatch.

    Per Architecture §6.5. The dispatcher:

    - Decides whether to surface based on severity + user preferences.
    - Honors quiet-hours suppression policy.
    - Honors per-cycle dedup state.
    - Returns a typed ``DispatchResult`` with the outcome.
    - Is thread-safe (services may dispatch from worker threads; UI
      adapter typically marshals to the UI thread).

    Implementations:

    - **Phase 10 UI ``QtNotificationDispatcher``**: ships the concrete
      adapter that surfaces toasts via ``QSystemTrayIcon`` + plays
      audio cues.
    - **Tests ``ListCollectingDispatcher``**: collects requests in a list
      for assertion.
    - **Lifecycle ``NoOpDispatcher``**: discards requests when
      ``NotificationPolicy.enabled_globally=False``.
    """

    def dispatch(self, request: NotificationRequest) -> DispatchResult:
        """Dispatch a generic notification.

        Returns:
            ``DispatchResult`` with delivery outcome + suppression reason.
        """
        ...

    def dispatch_toast(self, request: ToastRequest) -> DispatchResult:
        """Dispatch a toast / tray balloon (UI-tray-specific).

        Convenience method for cycle dispatch — the body of the toast
        is typically the case description; severity drives icon choice.
        """
        ...


__all__ = [
    'NotificationDispatcher',
]
