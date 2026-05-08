"""Tests for ``business_logic.deduplication`` (Step 7 — compute_dedup_key).

Per Phase 5 Implementation Blueprint §22.1 step 7 + §11.12.

Coverage targets (per Blueprint §11.12 + §11.13):
- Lower / trim normalization: ``"  Mark X  "`` and ``"mark x"`` produce
  same key.
- NFC normalization: composed and decomposed Arabic produce same key.
- Empty essential field: ``is_essential_complete=False``.
- Scope-aware: same fields different scope → different keys (`__eq__`
  False).
- Constraint match: BL key matches Database constraint normalization
  (lowercase + strip + NFC).
- Determinism: same input → same key.
- Hash equality (DedupKey usable as dict / set key).
"""

from __future__ import annotations

import unicodedata
from typing import Any

import pytest

from business_logic.deduplication.deduplication import CaseDedupInput, compute_dedup_key
from tests.unit.business_logic.conftest import StubDedupPolicy

# ────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────


def _input(
    *,
    case_data: dict[str, Any],
    scope: str = 'workspace1',
    fields: tuple[str, ...] = ('trademark_name', 'app_no', 'country'),
    essential_fields: frozenset[str] | None = None,
) -> CaseDedupInput:
    return CaseDedupInput(
        case_data=case_data,
        scope=scope,
        policy=StubDedupPolicy(
            fields=fields,
            essential_fields=essential_fields
            if essential_fields is not None
            else frozenset({'trademark_name'}),
        ),
    )


# ────────────────────────────────────────────────────────────────────────
# Lower / trim normalization
# ────────────────────────────────────────────────────────────────────────


class TestLowerTrimNormalization:
    def test_strips_leading_and_trailing_whitespace(self) -> None:
        a = compute_dedup_key(
            _input(case_data={'trademark_name': '  Mark X  ', 'app_no': '01', 'country': 'sa'})
        )
        b = compute_dedup_key(
            _input(case_data={'trademark_name': 'Mark X', 'app_no': '01', 'country': 'sa'})
        )
        assert a == b

    def test_case_insensitive(self) -> None:
        a = compute_dedup_key(
            _input(case_data={'trademark_name': 'MARK X', 'app_no': '01', 'country': 'SA'})
        )
        b = compute_dedup_key(
            _input(case_data={'trademark_name': 'mark x', 'app_no': '01', 'country': 'sa'})
        )
        assert a == b

    def test_combined_lower_and_trim(self) -> None:
        a = compute_dedup_key(
            _input(
                case_data={
                    'trademark_name': '  MARK X  ',
                    'app_no': '  TM-001  ',
                    'country': '  SA  ',
                }
            )
        )
        b = compute_dedup_key(
            _input(case_data={'trademark_name': 'mark x', 'app_no': 'tm-001', 'country': 'sa'})
        )
        assert a == b


# ────────────────────────────────────────────────────────────────────────
# NFC normalization
# ────────────────────────────────────────────────────────────────────────


class TestNFCNormalization:
    def test_composed_vs_decomposed_arabic(self) -> None:
        """Composed Arabic and NFD-decomposed Arabic should produce same
        key (BL applies NFC normalization per Blueprint §11.6).
        """
        composed = 'علامة'  # already NFC
        decomposed = unicodedata.normalize('NFD', composed)
        a = compute_dedup_key(
            _input(case_data={'trademark_name': composed, 'app_no': '01', 'country': 'sa'})
        )
        b = compute_dedup_key(
            _input(case_data={'trademark_name': decomposed, 'app_no': '01', 'country': 'sa'})
        )
        assert a == b


# ────────────────────────────────────────────────────────────────────────
# Empty / NULLIF semantics
# ────────────────────────────────────────────────────────────────────────


class TestNullifSemantics:
    def test_essential_field_empty_marks_incomplete(self) -> None:
        result = compute_dedup_key(
            _input(case_data={'trademark_name': '', 'app_no': '01', 'country': 'sa'})
        )
        assert result.is_essential_complete is False

    def test_essential_field_whitespace_only_marks_incomplete(self) -> None:
        result = compute_dedup_key(
            _input(case_data={'trademark_name': '   ', 'app_no': '01', 'country': 'sa'})
        )
        assert result.is_essential_complete is False

    def test_essential_field_none_marks_incomplete(self) -> None:
        result = compute_dedup_key(
            _input(case_data={'trademark_name': None, 'app_no': '01', 'country': 'sa'})
        )
        assert result.is_essential_complete is False

    def test_essential_field_present_marks_complete(self) -> None:
        result = compute_dedup_key(
            _input(case_data={'trademark_name': 'mark', 'app_no': '01', 'country': 'sa'})
        )
        assert result.is_essential_complete is True

    def test_non_essential_empty_does_not_affect_completeness(self) -> None:
        """Non-essential fields can be empty without flagging incomplete."""
        result = compute_dedup_key(
            _input(
                case_data={'trademark_name': 'mark', 'app_no': '', 'country': ''},
                essential_fields=frozenset({'trademark_name'}),
            ),
        )
        assert result.is_essential_complete is True


# ────────────────────────────────────────────────────────────────────────
# Scope-aware
# ────────────────────────────────────────────────────────────────────────


class TestScopeAwareness:
    def test_different_scope_different_key(self) -> None:
        a = compute_dedup_key(
            _input(
                case_data={'trademark_name': 'mark', 'app_no': '01', 'country': 'sa'},
                scope='workspace1',
            ),
        )
        b = compute_dedup_key(
            _input(
                case_data={'trademark_name': 'mark', 'app_no': '01', 'country': 'sa'},
                scope='workspace2',
            ),
        )
        assert a != b
        assert a.values == b.values  # values match
        assert a.scope != b.scope  # but scopes differ

    def test_same_scope_same_values_same_key(self) -> None:
        a = compute_dedup_key(
            _input(case_data={'trademark_name': 'mark', 'app_no': '01', 'country': 'sa'})
        )
        b = compute_dedup_key(
            _input(case_data={'trademark_name': 'mark', 'app_no': '01', 'country': 'sa'})
        )
        assert a == b
        assert hash(a) == hash(b)


# ────────────────────────────────────────────────────────────────────────
# Determinism + hash
# ────────────────────────────────────────────────────────────────────────


class TestDeterminismAndHash:
    @pytest.mark.parametrize(
        'data',
        [
            {'trademark_name': 'mark x', 'app_no': '01', 'country': 'sa'},
            {'trademark_name': 'علامة', 'app_no': '01', 'country': 'sa'},
            {'trademark_name': '', 'app_no': '01', 'country': 'sa'},
        ],
    )
    def test_same_input_same_output(self, data: dict[str, Any]) -> None:
        a = compute_dedup_key(_input(case_data=data))
        b = compute_dedup_key(_input(case_data=data))
        assert a == b
        assert hash(a) == hash(b)

    def test_dedup_keys_usable_as_set_members(self) -> None:
        keys = {
            compute_dedup_key(
                _input(case_data={'trademark_name': 'a', 'app_no': '1', 'country': 'sa'})
            ),
            compute_dedup_key(
                _input(case_data={'trademark_name': 'a', 'app_no': '1', 'country': 'sa'})
            ),
            compute_dedup_key(
                _input(case_data={'trademark_name': 'b', 'app_no': '1', 'country': 'sa'})
            ),
        }
        assert len(keys) == 2  # duplicates collapsed


# ────────────────────────────────────────────────────────────────────────
# Field ordering invariant
# ────────────────────────────────────────────────────────────────────────


class TestFieldOrdering:
    def test_values_emitted_in_policy_field_order(self) -> None:
        result = compute_dedup_key(
            _input(
                case_data={'trademark_name': 'mark', 'app_no': '01', 'country': 'sa'},
                fields=('country', 'trademark_name', 'app_no'),
            ),
        )
        assert result.values == ('sa', 'mark', '01')

    def test_missing_field_yields_empty_string(self) -> None:
        result = compute_dedup_key(
            _input(
                case_data={'trademark_name': 'mark'},  # missing app_no + country
                fields=('trademark_name', 'app_no', 'country'),
                essential_fields=frozenset({'trademark_name'}),
            ),
        )
        assert result.values == ('mark', '', '')
