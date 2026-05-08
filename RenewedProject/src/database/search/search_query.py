"""``SearchQuery`` DTO + builder.

Per Blueprint §11.5: per-column / per-scope filters compose into SQL
WHERE clauses. The ``SearchQuery`` is the consumer-facing filter shape;
``SearchRepository`` consumes it.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class SearchQuery:
    """Frozen filter shape for ``SearchRepository.search()``.

    Args:
        text: Substring text query (Arabic + English supported).
        scope: Workspace scope filter (mandatory).
        status_id: Optional status filter.
        user_field_filters: Optional per-user-field substring filters
            (key = field_name, value = substring).
        limit: Max rows to return (default 100).
    """

    text: str
    scope: str
    status_id: int | None = None
    user_field_filters: dict[str, str] = field(default_factory=dict)
    limit: int = 100


__all__ = ['SearchQuery']
