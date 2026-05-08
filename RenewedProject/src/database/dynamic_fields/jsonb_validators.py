"""JSONB shape validators (Database structural CHECK helpers).

Per Blueprint §10.4: Database enforces structural constraints (object-shape,
data_type enum); Business Logic enforces semantic rules (range, format).

These validators are runtime helpers for the Repository layer — Repository
calls them BEFORE INSERT/UPDATE to fail-fast on structural violations
without round-tripping to the DB.
"""

from __future__ import annotations

from typing import Any

from database.errors import InvalidFieldDefinitionError


def validate_user_fields_shape(value: Any) -> dict[str, Any]:
    """Confirm ``value`` is a JSON object (dict) for ``cases.user_fields``.

    Per Blueprint §10.4:
        CHECK (jsonb_typeof(user_fields) = 'object')

    Raises:
        InvalidFieldDefinitionError: ``value`` is not a dict.
    """
    if not isinstance(value, dict):
        raise InvalidFieldDefinitionError(
            f'user_fields must be a JSON object (dict); got {type(value).__name__}'
        )
    # Keys must be strings (JSON requirement).
    for key in value:
        if not isinstance(key, str):
            raise InvalidFieldDefinitionError(
                f'user_fields keys must be strings; got {type(key).__name__}'
            )
    return value


def validate_data_type_value(data_type: str, value: Any) -> Any:
    """Type-coerce / validate a single user_field value against its data_type.

    Implementation-side defensive guard. Business Logic owns semantic
    validation (range, regex); this is the type-shape check only.

    Args:
        data_type: One of ``text`` / ``number`` / ``date`` / ``boolean``.
        value: The raw value to validate.

    Raises:
        InvalidFieldDefinitionError: value cannot be coerced to data_type.
    """
    if data_type == 'text':
        if not isinstance(value, str):
            raise InvalidFieldDefinitionError(
                f'data_type=text requires str; got {type(value).__name__}'
            )
        return value
    if data_type == 'number':
        if not isinstance(value, int | float):
            raise InvalidFieldDefinitionError(
                f'data_type=number requires int/float; got {type(value).__name__}'
            )
        return value
    if data_type == 'boolean':
        if not isinstance(value, bool):
            raise InvalidFieldDefinitionError(
                f'data_type=boolean requires bool; got {type(value).__name__}'
            )
        return value
    if data_type == 'date':
        # Accept ISO-8601 strings or datetime objects; Repository round-trips.
        from datetime import date, datetime

        if isinstance(value, datetime | date):
            return value
        if isinstance(value, str):
            return value  # let Pydantic / SQLAlchemy parse downstream
        raise InvalidFieldDefinitionError(
            f'data_type=date requires str (ISO-8601) or datetime; got {type(value).__name__}'
        )
    raise InvalidFieldDefinitionError(f'unknown data_type: {data_type!r}')


__all__ = ['validate_data_type_value', 'validate_user_fields_shape']
