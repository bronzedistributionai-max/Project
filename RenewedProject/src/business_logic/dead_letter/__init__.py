"""``business_logic.dead_letter`` — dead-letter domain disposition rule.

Per BL Implementation Blueprint §14 + RCG-005 / F-023 + Phase 5 D-11.

CRITICAL boundary (per Blueprint §14.0):
This sub-package owns a **pure-function domain disposition rule**. It
is **NOT** a Cross-Cutting Reliability primitive. Cross-Cutting owns
``RetryPolicy`` / ``RetryExecutor`` / ``CircuitBreaker`` / etc.
"""

from __future__ import annotations

from business_logic.dead_letter.dead_letter_rules import (
    DeadLetterDecisionInput,
    classify_dead_letter,
)

__all__ = ['DeadLetterDecisionInput', 'classify_dead_letter']
