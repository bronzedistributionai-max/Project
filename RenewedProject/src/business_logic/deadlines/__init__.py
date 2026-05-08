"""``business_logic.deadlines`` — deadline classification rule.

Per BL Implementation Blueprint §7 + Phase 5 D-11.
"""

from __future__ import annotations

from business_logic.deadlines.deadlines import CaseDeadlineInput, classify

__all__ = ['CaseDeadlineInput', 'classify']
