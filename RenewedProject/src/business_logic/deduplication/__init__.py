"""``business_logic.deduplication`` — canonical dedup-key rule.

Per BL Implementation Blueprint §11 + Phase 5 D-11.
"""

from __future__ import annotations

from business_logic.deduplication.deduplication import (
    CaseDedupInput,
    compute_dedup_key,
)

__all__ = ['CaseDedupInput', 'compute_dedup_key']
