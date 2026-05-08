"""Tests for ``database.engine.transaction_context``."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text

from database.engine import IsolationLevel, TransactionContext
from database.errors import (
    CommitHookError,
    TransactionAlreadyEnteredError,
    TransactionNotActiveError,
)

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine


class TestTransactionContext:
    def test_basic_commit(self, engine: Engine) -> None:
        with TransactionContext(engine) as tx:
            tx.connection.execute(text("INSERT INTO status_meta (scope, name) VALUES ('w1', 'X')"))
        # Read the row.
        with engine.connect() as conn:
            row = conn.execute(text('SELECT name FROM status_meta')).first()
            assert row is not None
            assert row.name == 'X'

    def test_rollback_on_exception(self, engine: Engine) -> None:
        try:
            with TransactionContext(engine) as tx:
                tx.connection.execute(
                    text("INSERT INTO status_meta (scope, name) VALUES ('w1', 'Y')")
                )
                raise RuntimeError('boom')
        except RuntimeError:
            pass
        with engine.connect() as conn:
            row = conn.execute(text('SELECT COUNT(*) AS c FROM status_meta')).first()
            assert row is not None
            assert row.c == 0

    def test_post_commit_hook_fires_after_commit(self, engine: Engine) -> None:
        fired = []
        with TransactionContext(engine) as tx:
            tx.register_post_commit_hook(lambda: fired.append(1))
        assert fired == [1]

    def test_post_commit_hook_does_not_fire_on_rollback(self, engine: Engine) -> None:
        fired = []
        try:
            with TransactionContext(engine) as tx:
                tx.register_post_commit_hook(lambda: fired.append(1))
                raise RuntimeError('rollback')
        except RuntimeError:
            pass
        assert fired == []

    def test_commit_hook_property_alias(self, engine: Engine) -> None:
        fired = []
        with TransactionContext(engine) as tx:
            tx.commit_hook(lambda: fired.append(2))
        assert fired == [2]

    def test_double_enter_raises(self, engine: Engine) -> None:
        ctx = TransactionContext(engine)
        with ctx, pytest.raises(TransactionAlreadyEnteredError):
            ctx.__enter__()

    def test_connection_outside_with_raises(self, engine: Engine) -> None:
        ctx = TransactionContext(engine)
        with pytest.raises(TransactionNotActiveError):
            _ = ctx.connection

    def test_register_hook_outside_with_raises(self, engine: Engine) -> None:
        ctx = TransactionContext(engine)
        with pytest.raises(TransactionNotActiveError):
            ctx.register_post_commit_hook(lambda: None)

    def test_hook_failure_propagates_as_typed(self, engine: Engine) -> None:
        with pytest.raises(CommitHookError), TransactionContext(engine) as tx:
            tx.register_post_commit_hook(lambda: (_ for _ in ()).throw(ValueError('bad')))

    def test_isolation_level_serializable(self, engine: Engine) -> None:
        # PostgreSQL supports SERIALIZABLE natively (per Blueprint §8.2 +
        # §8.3 import-strategy candidate). Just verify the context manager
        # accepts the level + propagates it through the property.
        with TransactionContext(engine, isolation=IsolationLevel.SERIALIZABLE) as tx:
            assert tx.isolation is IsolationLevel.SERIALIZABLE

    def test_multiple_hooks_fire_in_registration_order(self, engine: Engine) -> None:
        order = []
        with TransactionContext(engine) as tx:
            tx.register_post_commit_hook(lambda: order.append('a'))
            tx.register_post_commit_hook(lambda: order.append('b'))
            tx.register_post_commit_hook(lambda: order.append('c'))
        assert order == ['a', 'b', 'c']
