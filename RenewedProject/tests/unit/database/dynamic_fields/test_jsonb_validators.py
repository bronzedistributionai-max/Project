"""Tests for ``database.dynamic_fields.jsonb_validators``."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from database.dynamic_fields import (
    validate_data_type_value,
    validate_user_fields_shape,
)
from database.errors import InvalidFieldDefinitionError


class TestValidateUserFieldsShape:
    def test_dict_passes(self) -> None:
        assert validate_user_fields_shape({'a': 1}) == {'a': 1}

    def test_list_rejected(self) -> None:
        with pytest.raises(InvalidFieldDefinitionError):
            validate_user_fields_shape([1, 2, 3])

    def test_string_rejected(self) -> None:
        with pytest.raises(InvalidFieldDefinitionError):
            validate_user_fields_shape('not-a-dict')

    def test_non_string_keys_rejected(self) -> None:
        with pytest.raises(InvalidFieldDefinitionError):
            validate_user_fields_shape({1: 'a'})


class TestValidateDataTypeValue:
    def test_text_accepts_str(self) -> None:
        assert validate_data_type_value('text', 'hello') == 'hello'

    def test_text_rejects_int(self) -> None:
        with pytest.raises(InvalidFieldDefinitionError):
            validate_data_type_value('text', 123)

    def test_number_accepts_int_and_float(self) -> None:
        assert validate_data_type_value('number', 42) == 42
        assert validate_data_type_value('number', 3.14) == 3.14

    def test_boolean_accepts_bool(self) -> None:
        assert validate_data_type_value('boolean', True) is True

    def test_boolean_rejects_int(self) -> None:
        with pytest.raises(InvalidFieldDefinitionError):
            validate_data_type_value('boolean', 1)

    def test_date_accepts_datetime(self) -> None:
        d = datetime(2026, 5, 8)
        assert validate_data_type_value('date', d) is d

    def test_date_accepts_date(self) -> None:
        d = date(2026, 5, 8)
        assert validate_data_type_value('date', d) is d

    def test_date_accepts_iso_string(self) -> None:
        assert validate_data_type_value('date', '2026-05-08') == '2026-05-08'

    def test_unknown_data_type_raises(self) -> None:
        with pytest.raises(InvalidFieldDefinitionError):
            validate_data_type_value('frobnicate', 'x')
