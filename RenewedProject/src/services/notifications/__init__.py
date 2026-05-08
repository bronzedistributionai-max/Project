"""Notifications sub-package (Sub-phase 6b — Step 9 + Step 11).

Per Phase 6 ``02_decisions_log.md`` D-02 (sub-package layout). Modules:

- ``dispatcher_port`` — NotificationDispatcher Protocol + UI adapter contract (Step 9).
- ``request_models`` — NotificationRequest + ToastRequest (frozen dataclasses).
- ``cycle_context`` — CycleContext (passed into NotificationCycleService).
"""

from __future__ import annotations

from services.notifications.cycle_context import CycleContext
from services.notifications.dispatcher_port import NotificationDispatcher
from services.notifications.request_models import (
    DispatchResult,
    NotificationRequest,
    NotificationSeverity,
    ToastRequest,
)

__all__ = [
    'CycleContext',
    'DispatchResult',
    'NotificationDispatcher',
    'NotificationRequest',
    'NotificationSeverity',
    'ToastRequest',
]
