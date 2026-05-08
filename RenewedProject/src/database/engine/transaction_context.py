"""``TransactionContext`` — canonical transaction boundary with post-commit hooks.

Per Architecture §12.1.2 (Transaction contract — RCG-003 / F-012 reconciliation)
+ Blueprint §6.4 + §8.1.

The context manager:
1. Acquires a SQLAlchemy ``Connection`` from the pool.
2. Opens a transaction at the requested isolation level.
3. Yields ``self`` (so callers access ``connection`` + ``register_post_commit_hook``).
4. On normal exit → COMMIT → fire registered post-commit hooks → release.
5. On exception → ROLLBACK → release → re-raise (hooks NOT fired).

Post-commit hooks (canonical name per Architecture §12.1.2.1 — RCG-003 / F-012):
- Registered via ``register_post_commit_hook(callback)`` method.
- ``commit_hook`` property returns the registration token (consumer-friendly
  shorthand for ``event_publisher.publish_after_commit(commit_hook=tx.commit_hook)``).
- Fire AFTER commit, BEFORE ``__exit__`` returns.
- Failures inside callbacks DO NOT roll back already-committed business state;
  they raise ``CommitHookError`` which the caller may handle.
- On rollback, hooks DO NOT fire.

Phase 4 D-05.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from types import TracebackType
from typing import TYPE_CHECKING, Any

from database.engine.isolation_level import IsolationLevel
from database.errors import (
    CommitHookError,
    TransactionAlreadyEnteredError,
    TransactionNotActiveError,
)

if TYPE_CHECKING:
    from sqlalchemy import Connection
    from sqlalchemy.engine import Engine

#: Type alias for post-commit hook callbacks (zero-arg, return None).
PostCommitHook = Callable[[], None]
#: Alias for the ``commit_hook`` property — same signature.
CommitHookCallable = PostCommitHook


class TransactionContext:
    """Canonical transaction boundary.

    Construction is internal — callers obtain instances from
    ``DatabaseEngine.transaction(...)``.

    Args:
        engine: The SQLAlchemy ``Engine`` to lease from.
        isolation: Documented isolation level (default ``READ_COMMITTED``).

    State machine:
        UNENTERED → ACTIVE (after ``__enter__``) → COMMITTED (normal exit) | ROLLED_BACK (exception).
    """

    def __init__(
        self,
        engine: Engine,
        *,
        isolation: IsolationLevel = IsolationLevel.READ_COMMITTED,
    ) -> None:
        self._engine = engine
        self._isolation = isolation
        self._lock = threading.RLock()
        self._connection: Connection | None = None
        # SQLAlchemy ``RootTransaction`` handle (or None when unentered).
        # Typed ``Any`` because the public type ``sqlalchemy.engine.Transaction``
        # is generic in 2.0 and surfaces as a forward reference.
        self._transaction: Any = None
        self._hooks: list[PostCommitHook] = []
        self._entered: bool = False
        self._committed: bool = False

    # ─────────────────────────────────────────────────────────────────
    # Public API
    # ─────────────────────────────────────────────────────────────────

    @property
    def connection(self) -> Connection:
        """The active SQLAlchemy ``Connection`` (raises if not entered)."""
        if self._connection is None:
            raise TransactionNotActiveError(
                'TransactionContext not entered — use `with engine.transaction() as tx:`'
            )
        return self._connection

    @property
    def isolation(self) -> IsolationLevel:
        return self._isolation

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._entered and not self._committed

    def register_post_commit_hook(self, callback: PostCommitHook) -> None:
        """Register a zero-arg callback to fire after COMMIT.

        Hooks fire AFTER commit, BEFORE ``__exit__`` returns. On rollback,
        hooks DO NOT fire.

        Per Architecture §12.1.2 + RCG-003 / F-012 reconciliation.
        """
        with self._lock:
            if not self._entered:
                raise TransactionNotActiveError(
                    'cannot register hook — TransactionContext not entered'
                )
            if self._committed:
                # Already committed — fire immediately (caller raced with __exit__).
                # This preserves the contract "hook fires after commit".
                self._invoke_hook(callback)
                return
            self._hooks.append(callback)

    @property
    def commit_hook(self) -> Callable[[PostCommitHook], None]:
        """Convenience property — alias for ``register_post_commit_hook``.

        Per Architecture §12.1.2: enables the consumer-friendly pattern
        ``event_publisher.publish_after_commit(commit_hook=tx.commit_hook)``.
        """
        return self.register_post_commit_hook

    # ─────────────────────────────────────────────────────────────────
    # Context manager protocol
    # ─────────────────────────────────────────────────────────────────

    def __enter__(self) -> TransactionContext:
        with self._lock:
            if self._entered:
                raise TransactionAlreadyEnteredError('TransactionContext already entered')
            self._entered = True
            connection = self._engine.connect()
            try:
                # Apply isolation level. PostgreSQL natively supports all three
                # values declared in ``IsolationLevel`` (READ COMMITTED /
                # REPEATABLE READ / SERIALIZABLE) per Blueprint §8.2. The
                # canonical wire-string is exactly the enum value.
                connection = connection.execution_options(isolation_level=self._isolation.value)
                # Begin the transaction explicitly. SQLAlchemy 2.0's
                # ``begin()`` returns a ``RootTransaction`` we manage manually.
                transaction = connection.begin()
            except Exception:
                connection.close()
                raise
            self._connection = connection
            self._transaction = transaction
            return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        with self._lock:
            try:
                if exc_type is None:
                    # Normal exit → COMMIT.
                    if self._transaction is not None:
                        self._transaction.commit()
                    self._committed = True
                    self._fire_post_commit_hooks()
                else:
                    # Exception → ROLLBACK; hooks do NOT fire.
                    if self._transaction is not None:
                        self._transaction.rollback()
            finally:
                if self._connection is not None:
                    self._connection.close()
                self._connection = None
                self._transaction = None

    # ─────────────────────────────────────────────────────────────────
    # Internals
    # ─────────────────────────────────────────────────────────────────

    def _fire_post_commit_hooks(self) -> None:
        """Invoke every registered hook in registration order.

        Per Architecture §12.1.2: callback failures DO NOT roll back already-
        committed business state. We collect failures and re-raise as a single
        CommitHookError after every hook has run.
        """
        failures: list[tuple[PostCommitHook, BaseException]] = []
        for hook in self._hooks:
            try:
                hook()
            except Exception as exc:
                failures.append((hook, exc))
        self._hooks.clear()
        if failures:
            # Surface a typed error; first cause attached for debugging.
            _first_hook, first_exc = failures[0]
            wrapped = CommitHookError(
                f'{len(failures)} post-commit hook(s) failed; first: '
                f'{type(first_exc).__name__}: {first_exc}'
            )
            wrapped.__cause__ = first_exc
            raise wrapped

    def _invoke_hook(self, hook: PostCommitHook) -> None:
        try:
            hook()
        except Exception as exc:
            wrapped = CommitHookError(
                f'late-registered post-commit hook failed: {type(exc).__name__}: {exc}'
            )
            wrapped.__cause__ = exc
            raise wrapped from exc


__all__ = ['CommitHookCallable', 'PostCommitHook', 'TransactionContext']
