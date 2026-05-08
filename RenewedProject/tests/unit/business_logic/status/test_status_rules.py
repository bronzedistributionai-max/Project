"""Tests for ``business_logic.status_rules`` (Step 8).

Per Phase 5 Implementation Blueprint §22.1 step 8 + §12.11.

Coverage targets (per Blueprint §12.11 + §12.12):
- Length cap test (101 chars → blocking).
- Allowed chars test (special unicode allowed by policy).
- NULL byte rejection test.
- Empty / whitespace-only name rejection.
- Status mapping exact match.
- Status mapping case-insensitive match.
- Status mapping fuzzy match (with policy threshold).
- Status mapping unmatched + suggestions.
"""

from __future__ import annotations

from typing import Any

import pytest

from business_logic.contracts.errors import ReasonCode, Severity
from business_logic.contracts.results import MatchQuality, StatusOption
from business_logic.status.status_rules import (
    StatusMappingInput,
    StatusValidationInput,
    map_status_for_import,
    validate_status_value,
)
from tests.unit.business_logic.conftest import StubStatusPolicy

# ────────────────────────────────────────────────────────────────────────
# Validation tests (per Blueprint §12.11)
# ────────────────────────────────────────────────────────────────────────


def _val_input(
    status_data: dict[str, Any], policy: StubStatusPolicy | None = None
) -> StatusValidationInput:
    return StatusValidationInput(
        status_data=status_data,
        scope='workspace1',
        policy=policy or StubStatusPolicy(),
    )


class TestValidateStatusValue:
    def test_valid_simple_name(self) -> None:
        result = validate_status_value(_val_input({'name': 'Active'}))
        assert result.is_valid is True
        assert result.errors == ()

    def test_valid_arabic_name(self) -> None:
        result = validate_status_value(_val_input({'name': 'نشط'}))
        assert result.is_valid is True

    def test_valid_with_digits_spaces_hyphens(self) -> None:
        result = validate_status_value(_val_input({'name': 'In Progress - 2'}))
        assert result.is_valid is True

    def test_empty_name_blocking(self) -> None:
        result = validate_status_value(_val_input({'name': ''}))
        assert result.is_valid is False
        assert any(e.code == ReasonCode.STATUS_NAME_EMPTY for e in result.errors)
        assert all(e.severity == Severity.BLOCKING for e in result.errors)

    def test_whitespace_only_name_blocking(self) -> None:
        result = validate_status_value(_val_input({'name': '   '}))
        assert result.is_valid is False
        assert any(e.code == ReasonCode.STATUS_NAME_EMPTY for e in result.errors)

    def test_missing_name_blocking(self) -> None:
        result = validate_status_value(_val_input({}))
        assert result.is_valid is False
        assert any(e.code == ReasonCode.STATUS_NAME_EMPTY for e in result.errors)

    def test_too_long_name_blocking(self) -> None:
        result = validate_status_value(
            _val_input({'name': 'A' * 101}, StubStatusPolicy(max_name_length=100)),
        )
        assert result.is_valid is False
        assert any(e.code == ReasonCode.STATUS_NAME_TOO_LONG for e in result.errors)

    def test_at_max_length_valid(self) -> None:
        result = validate_status_value(
            _val_input({'name': 'A' * 100}, StubStatusPolicy(max_name_length=100)),
        )
        assert result.is_valid is True

    def test_null_byte_rejected(self) -> None:
        result = validate_status_value(_val_input({'name': 'Active\x00name'}))
        assert result.is_valid is False
        assert any(e.code == ReasonCode.STATUS_NAME_NULL_BYTE for e in result.errors)

    def test_disallowed_chars_rejected(self) -> None:
        """Symbols like ``@``, ``#``, ``$`` are NOT in the allowed set
        (letters / digits / spaces / hyphens / Arabic chars per Blueprint §12.3).
        """
        result = validate_status_value(_val_input({'name': 'Active@home'}))
        assert result.is_valid is False
        assert any(e.code == ReasonCode.STATUS_NAME_INVALID_CHARS for e in result.errors)


# ────────────────────────────────────────────────────────────────────────
# Mapping tests (per Blueprint §12.11)
# ────────────────────────────────────────────────────────────────────────


def _map_input(
    *,
    import_value: str,
    available: tuple[StatusOption, ...] = (
        StatusOption(status_id=1, name='Active'),
        StatusOption(status_id=2, name='Pending'),
        StatusOption(status_id=3, name='Closed'),
    ),
    policy: StubStatusPolicy | None = None,
) -> StatusMappingInput:
    return StatusMappingInput(
        import_value=import_value,
        available_statuses=available,
        scope='workspace1',
        policy=policy or StubStatusPolicy(fuzzy_match_threshold=0.85),
    )


class TestMapStatusForImport:
    def test_exact_match(self) -> None:
        result = map_status_for_import(_map_input(import_value='Active'))
        assert result.match_quality == MatchQuality.EXACT
        assert result.matched_status_id == 1
        assert result.suggestions == ()

    def test_case_insensitive_match(self) -> None:
        result = map_status_for_import(_map_input(import_value='active'))
        assert result.match_quality == MatchQuality.CASE_INSENSITIVE
        assert result.matched_status_id == 1

    def test_uppercase_match(self) -> None:
        result = map_status_for_import(_map_input(import_value='ACTIVE'))
        assert result.match_quality == MatchQuality.CASE_INSENSITIVE
        assert result.matched_status_id == 1

    def test_whitespace_normalized(self) -> None:
        result = map_status_for_import(_map_input(import_value='  Active  '))
        assert result.match_quality == MatchQuality.CASE_INSENSITIVE
        assert result.matched_status_id == 1

    def test_fuzzy_match_above_threshold(self) -> None:
        """A small typo (1 char different) in a 7-char name yields ratio
        ~0.86 — above default threshold 0.85 → FUZZY match.
        """
        result = map_status_for_import(
            _map_input(
                import_value='Pendinng',  # one extra 'n'
                policy=StubStatusPolicy(fuzzy_match_threshold=0.80),
            ),
        )
        assert result.match_quality == MatchQuality.FUZZY
        assert result.matched_status_id == 2

    def test_unmatched_below_threshold(self) -> None:
        result = map_status_for_import(
            _map_input(
                import_value='Completely Different',
                policy=StubStatusPolicy(fuzzy_match_threshold=0.85),
            ),
        )
        assert result.match_quality == MatchQuality.UNMATCHED
        assert result.matched_status_id is None
        assert len(result.suggestions) >= 1  # at least one suggestion

    def test_empty_available_statuses_unmatched(self) -> None:
        result = map_status_for_import(_map_input(import_value='Active', available=()))
        assert result.match_quality == MatchQuality.UNMATCHED
        assert result.matched_status_id is None
        assert result.suggestions == ()


# ────────────────────────────────────────────────────────────────────────
# Determinism
# ────────────────────────────────────────────────────────────────────────


class TestDeterminism:
    @pytest.mark.parametrize(
        'name',
        ['Active', 'نشط', '', 'A' * 101, 'Active@home'],
    )
    def test_validate_status_value_deterministic(self, name: str) -> None:
        a = validate_status_value(_val_input({'name': name}))
        b = validate_status_value(_val_input({'name': name}))
        assert a == b

    def test_map_deterministic(self) -> None:
        a = map_status_for_import(_map_input(import_value='active'))
        b = map_status_for_import(_map_input(import_value='active'))
        assert a == b
