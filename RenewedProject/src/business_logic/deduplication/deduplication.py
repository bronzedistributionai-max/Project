"""Deduplication rules — pure deterministic ``compute_dedup_key``.

Per BL Implementation Blueprint §11 (lines 1175-1262).

CRITICAL design rules:

- Pure function. No I/O. No globals. No system clock.
- Returns canonical ``DedupKey`` per Blueprint §11.5; equality + hash
  are derived from ``(scope, values)`` so the result is safe to use as
  a dict key / set member.
- Database storage layer enforces uniqueness via a partial unique index
  ``WHERE deleted_at IS NULL`` per `02_database/future` §5; this BL
  function produces the canonical key the constraint matches by
  construction.
- 3-tuple ``(LOWER(TRIM(trademark_name)), LOWER(TRIM(app_no)), LOWER(TRIM(country)))``
  per legacy `current/06` + Blueprint §11.2. Configurable via
  ``policy.fields`` for future field-list changes.

Normalization steps applied to each field value (per Blueprint §11.6):

- ``str(...)`` to coerce non-string values.
- ``strip()`` to remove leading / trailing whitespace.
- ``lower()`` for case-insensitive comparison.
- Unicode NFC normalization (matches Database storage; per Blueprint §11.6).

NULLIF / empty semantics (per Blueprint §11.7):

- An empty essential field still appears in the key (as empty string)
  but ``is_essential_complete`` is set to ``False`` so the caller can
  treat the row as "cannot dedup against complete keys".
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from business_logic.contracts.policies import DedupPolicy
from business_logic.contracts.results import DedupKey


@dataclass(frozen=True, slots=True)
class CaseDedupInput:
    """Input to ``compute_dedup_key(...)`` per Blueprint §11.4.

    ``case_data`` is a mapping (case payload extracted from row /
    record). ``scope`` is the workspace identifier. ``policy`` declares
    which fields compose the key.
    """

    case_data: Mapping[str, Any]
    scope: str
    policy: DedupPolicy


def _normalize_field_value(value: object) -> str:
    """Normalize a single field value to its canonical string form.

    Per Blueprint §11.6 — ``str → strip → lower → NFC``.

    ``None`` collapses to empty string (NULLIF semantics per §11.7).
    Bool values are kept as their string form (``"True"`` / ``"False"``)
    even after lower-casing — bool fields are unusual in dedup keys but
    we don't accidentally collapse them with int 0/1.
    """
    if value is None:
        return ''
    text = str(value).strip().lower()
    return unicodedata.normalize('NFC', text)


def compute_dedup_key(input_: CaseDedupInput) -> DedupKey:
    """Compute the canonical ``DedupKey`` for a case payload.

    Pure deterministic per Blueprint §11.

    Returns ``DedupKey(scope, values, is_essential_complete)``:

    - ``scope``: the workspace scope.
    - ``values``: normalized values in ``policy.fields`` order.
    - ``is_essential_complete``: ``True`` when every essential field
      (``policy.essential_fields``) has a non-empty normalized value.
    """
    normalized_values: list[str] = []
    essential_complete = True
    for field_name in input_.policy.fields:
        raw = input_.case_data.get(field_name)
        normalized = _normalize_field_value(raw)
        normalized_values.append(normalized)
        if field_name in input_.policy.essential_fields and not normalized:
            essential_complete = False

    return DedupKey(
        scope=input_.scope,
        values=tuple(normalized_values),
        is_essential_complete=essential_complete,
    )


__all__ = ['CaseDedupInput', 'compute_dedup_key']
