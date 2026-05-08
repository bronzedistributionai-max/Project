"""Tests for ``database.repositories.column_meta_repository`` — F-017 generation guard."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from database.dynamic_fields import with_generation_guard
from database.errors import (
    InvalidFieldDefinitionError,
    MetadataConflictError,
)

if TYPE_CHECKING:
    from database.repositories import ColumnMetaRepository


class TestColumnMetaRepository:
    def test_add_field_returns_generation(self, column_meta_repo: ColumnMetaRepository) -> None:
        gen = column_meta_repo.add_field(
            scope='w1',
            field_name='app_no',
            data_type='text',
            is_essential=True,
        )
        assert gen >= 1

    def test_add_invalid_data_type_raises(self, column_meta_repo: ColumnMetaRepository) -> None:
        with pytest.raises(InvalidFieldDefinitionError):
            column_meta_repo.add_field(
                scope='w1',
                field_name='x',
                data_type='invalid',
            )

    def test_get_meta_lists_fields(self, column_meta_repo: ColumnMetaRepository) -> None:
        column_meta_repo.add_field(scope='w1', field_name='a', data_type='text')
        column_meta_repo.add_field(scope='w1', field_name='b', data_type='number')
        rows = column_meta_repo.get_meta(scope='w1')
        names = {r.field_name for r in rows}
        assert names == {'a', 'b'}

    def test_remove_field_increments_generation(
        self, column_meta_repo: ColumnMetaRepository
    ) -> None:
        gen1 = column_meta_repo.add_field(scope='w1', field_name='x', data_type='text')
        gen2 = column_meta_repo.remove_field(scope='w1', field_name='x')
        assert gen2 > gen1

    def test_set_essential_role_increments_generation(
        self, column_meta_repo: ColumnMetaRepository
    ) -> None:
        gen1 = column_meta_repo.add_field(scope='w1', field_name='x', data_type='text')
        gen2 = column_meta_repo.set_essential_role(
            scope='w1', field_name='x', role='trademark_name'
        )
        assert gen2 > gen1

    def test_get_generation_returns_max(self, column_meta_repo: ColumnMetaRepository) -> None:
        column_meta_repo.add_field(scope='w1', field_name='a', data_type='text')
        column_meta_repo.add_field(scope='w1', field_name='b', data_type='text')
        gen = column_meta_repo.get_generation(scope='w1')
        assert gen >= 2

    def test_verify_generation_pass(self, column_meta_repo: ColumnMetaRepository) -> None:
        gen = column_meta_repo.add_field(scope='w1', field_name='a', data_type='text')
        # Match → no raise.
        assert column_meta_repo.verify_generation(scope='w1', expected=gen) is True

    def test_verify_generation_mismatch_raises(
        self, column_meta_repo: ColumnMetaRepository
    ) -> None:
        column_meta_repo.add_field(scope='w1', field_name='a', data_type='text')
        with pytest.raises(MetadataConflictError):
            column_meta_repo.verify_generation(scope='w1', expected=999999)

    def test_with_generation_guard_helper(self, column_meta_repo: ColumnMetaRepository) -> None:
        column_meta_repo.add_field(scope='w1', field_name='x', data_type='text')

        # Operation that doesn't mutate metadata succeeds.
        def op(snapshot: int) -> str:
            return f'ok-{snapshot}'

        result = with_generation_guard(column_meta_repo, scope='w1', operation=op)
        assert result.startswith('ok-')

    def test_with_generation_guard_mutation_raises(
        self, column_meta_repo: ColumnMetaRepository
    ) -> None:
        column_meta_repo.add_field(scope='w1', field_name='x', data_type='text')

        # Operation that DOES mutate metadata mid-flight → guard trips.
        def op(_snapshot: int) -> None:
            column_meta_repo.add_field(scope='w1', field_name='y', data_type='text')

        with pytest.raises(MetadataConflictError):
            with_generation_guard(column_meta_repo, scope='w1', operation=op)

    def test_per_scope_independence(self, column_meta_repo: ColumnMetaRepository) -> None:
        column_meta_repo.add_field(scope='w1', field_name='only_w1', data_type='text')
        rows_w1 = column_meta_repo.get_meta(scope='w1')
        rows_w2 = column_meta_repo.get_meta(scope='w2')
        assert any(r.field_name == 'only_w1' for r in rows_w1)
        assert not any(r.field_name == 'only_w1' for r in rows_w2)
