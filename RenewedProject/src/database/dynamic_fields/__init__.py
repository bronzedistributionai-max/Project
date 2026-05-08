"""``dynamic_fields/`` — JSONB structural validators + F-017 generation guard.

Per Blueprint §10 + Architecture §7.4 (Direction A — JSONB approved).
"""

from __future__ import annotations

from database.dynamic_fields.generation_guard import with_generation_guard
from database.dynamic_fields.jsonb_validators import (
    validate_data_type_value,
    validate_user_fields_shape,
)

__all__ = [
    'validate_data_type_value',
    'validate_user_fields_shape',
    'with_generation_guard',
]
