"""``business_logic.notifications`` — notification decision rule.

Per BL Implementation Blueprint §9 + Phase 5 D-11.
"""

from __future__ import annotations

from business_logic.notifications.notifications import (
    NotificationDecisionInput,
    decide_notification,
)

__all__ = ['NotificationDecisionInput', 'decide_notification']
