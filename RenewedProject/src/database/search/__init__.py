"""``search/`` — pg_trgm helpers + SearchQuery DTO.

Per Blueprint §11 (PostgreSQL pg_trgm + GIN partial indexes).

PostgreSQL is the only source of truth for this layer (per user directive
2026-05-08 + Audit fix B-05 / R-04).
"""

from __future__ import annotations

from database.search.pgtrgm_helpers import (
    ensure_pg_trgm_installed,
    trigram_match,
    trigram_similarity,
)
from database.search.search_query import SearchQuery

__all__ = [
    'SearchQuery',
    'ensure_pg_trgm_installed',
    'trigram_match',
    'trigram_similarity',
]
