"""Shared pytest fixtures for Database tests — PostgreSQL only.

Per user directive 2026-05-08 + Blueprint §15.2 + §16.1 step 1: PostgreSQL
is the only acceptance harness for the Database layer. SQLite is forbidden
as an acceptance test (Phase 4 D-04 REVOKED in
`reports/execution/phase_04/02_decisions_log.md` D-24).

Two execution modes (per D-24 §B — strict-acceptance enforcement):

* **Local developer mode** (default — env var ``REQUIRE_POSTGRES`` unset
  or false): if the PostgreSQL test container is unreachable, the
  ``tests/unit/database`` test items are skipped with a clear message so
  unrelated unit tests (Phase 1 / 2 / 3 / cross-cutting) can still run.
  Skips are loud, not silent — every Database test prints the skip
  reason citing this rule.

* **Acceptance / CI mode** (``REQUIRE_POSTGRES=1`` set): if the
  PostgreSQL test container is unreachable, the entire pytest session is
  failed via ``pytest.UsageError`` **before** any test is collected.
  Skipping is forbidden in this mode — silent skip would let CI mark a
  build green without exercising the Database layer, defeating the
  user-directive 2026-05-08 acceptance gate. See D-24 §B for the
  governing decision.

Fixtures:
- ``engine`` (session-scoped) — connects to the PostgreSQL test container
  (default URL via ``POSTGRES_TEST_URL`` env var or
  ``docker-compose.test.yml`` defaults). Drops + recreates ``public``
  schema then runs ``alembic upgrade head`` once per session.
- ``db_connection`` (function-scoped) — opens a per-test connection inside
  a transaction that is rolled back at teardown so tests don't pollute
  each other.
- Repository fixtures consume ``engine`` directly (Repositories own their
  own short transactions per write method per Blueprint §7).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import TYPE_CHECKING

import pytest

from database.audit import AuditEventPublisher, AuditFailureLatch
from database.repositories import (
    CaseRepository,
    ColumnMetaRepository,
    HistoryRepository,
    SearchRepository,
    SettingsStorageRepository,
    StatusRepository,
)
from tests._db_harness import (
    get_postgres_test_url,
    is_postgres_reachable,
    session_engine,
)

#: Env var that flips the harness into «strict acceptance» mode.
#: Truthy values (``1`` / ``true`` / ``yes`` — case-insensitive) are honored.
#: CI workflows + Phase-4-acceptance gate runs MUST set this so a missing
#: PostgreSQL container becomes a hard failure, not a silent skip.
_REQUIRE_POSTGRES_ENV = 'REQUIRE_POSTGRES'
_TRUTHY = frozenset({'1', 'true', 'yes', 'on'})


def _require_postgres_mode() -> bool:
    """Return True iff ``REQUIRE_POSTGRES`` is set to a truthy value."""
    raw = os.environ.get(_REQUIRE_POSTGRES_ENV, '').strip().lower()
    return raw in _TRUTHY


if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from configuration.identity import AuditContext


class _StubEventPublisher:
    """Captures published events for assertions.

    Matches Phase 1 ``EventPublisher`` Protocol (positional event_name + payload).
    """

    def __init__(self) -> None:
        self.events: list[tuple[str, object]] = []

    def publish(
        self,
        event_name: str,
        payload: object,
        correlation_context: object | None = None,
        causation_id: str | None = None,
    ) -> None:
        del correlation_context, causation_id
        self.events.append((event_name, payload))

    def publish_after_commit(
        self,
        event_name: str,
        payload: object,
        commit_hook: object,
        correlation_context: object | None = None,
        causation_id: str | None = None,
    ) -> None:
        del commit_hook, correlation_context, causation_id
        self.events.append((event_name, payload))

    def close(self) -> None:
        pass


# ─────────────────────────────────────────────────────────────────────
# Session-scoped engine fixture (PostgreSQL only).
# ─────────────────────────────────────────────────────────────────────


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Decide what to do with Database tests based on PG reachability + mode.

    * If PG is reachable → no-op (tests run normally).
    * If PG is unreachable AND ``REQUIRE_POSTGRES=1`` → raise
      ``pytest.UsageError`` to fail the whole session loudly. This is the
      acceptance / CI mode mandated by D-24 §B.
    * If PG is unreachable AND ``REQUIRE_POSTGRES`` is not set → skip
      ONLY the ``tests/unit/database`` items so local dev iteration on
      unrelated tests still works, but Database acceptance is NOT
      claimed in this run.

    Per user directive 2026-05-08 + Audit Fix B-01/B-02 + D-24 §B.
    SQLite is NOT used as a fallback under either mode.
    """
    del config
    pg_url = get_postgres_test_url()
    if is_postgres_reachable(pg_url):
        return

    if _require_postgres_mode():
        # CI / acceptance gate — silent skip is forbidden per D-24 §B.
        msg = (
            f'REQUIRE_POSTGRES=1 but PostgreSQL test harness is unreachable '
            f'at {pg_url!r}. Per `reports/execution/phase_04/02_decisions_log.md` '
            f'D-24 §B, Database tests MUST run on PostgreSQL in CI / '
            f'acceptance mode; silent skip is forbidden. To bring up the '
            f'harness locally: `docker compose -f docker-compose.test.yml '
            f'up -d postgres-test`. To target a remote PG, set '
            f'POSTGRES_TEST_URL.'
        )
        raise pytest.UsageError(msg)

    # Local developer mode — skip Database tests with a loud reason so the
    # operator sees exactly what was skipped and why.
    skip_marker = pytest.mark.skip(
        reason=(
            f'PostgreSQL test harness unreachable at {pg_url!r} '
            '— bring it up with `docker compose -f docker-compose.test.yml '
            'up -d postgres-test` or set POSTGRES_TEST_URL. SQLite is NOT a '
            'valid fallback for Database tests (per user directive 2026-05-08 '
            '+ Audit Fix B-01/B-02). Note: this skip is allowed in LOCAL '
            'mode only; CI / acceptance runs MUST set REQUIRE_POSTGRES=1 '
            'so this same condition becomes a hard failure (D-24 §B).'
        )
    )
    for item in items:
        # Only skip database tests; other unit tests should still run.
        if 'tests/unit/database' in str(item.fspath).replace('\\', '/'):
            item.add_marker(skip_marker)


@pytest.fixture(scope='session')
def engine() -> Iterator[Engine]:
    """Session-scoped PostgreSQL engine.

    Drops + recreates the ``public`` schema once per session, then runs
    ``alembic upgrade head`` against the fresh schema.
    """
    with session_engine() as eng:
        yield eng


# ─────────────────────────────────────────────────────────────────────
# Per-test cleanup: TRUNCATE the data tables between tests.
#
# We don't wrap each test in a SAVEPOINT because the Repository methods
# open their own short transactions internally (per Blueprint §7) and
# rollback would interfere with the OCC + audit-with-operation tests.
# Instead, before each test we TRUNCATE all data tables (CASCADE handles
# FK ordering) — schema + alembic_version are preserved.
# ─────────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _truncate_data_tables_between_tests(engine: Engine) -> Iterator[None]:
    from sqlalchemy import text

    yield
    with engine.begin() as conn:
        conn.execute(
            text(
                'TRUNCATE TABLE history_log, cases_attachments, cases, '
                'column_meta, status_meta, app_settings RESTART IDENTITY CASCADE'
            )
        )


# ─────────────────────────────────────────────────────────────────────
# Repository fixtures (function-scoped — fresh latch per test).
# ─────────────────────────────────────────────────────────────────────


@pytest.fixture
def stub_publisher() -> _StubEventPublisher:
    return _StubEventPublisher()


@pytest.fixture
def audit_publisher(stub_publisher: _StubEventPublisher) -> AuditEventPublisher:
    return AuditEventPublisher(stub_publisher)


@pytest.fixture
def audit_latch(audit_publisher: AuditEventPublisher) -> AuditFailureLatch:
    return AuditFailureLatch(audit_publisher, threshold=3)


@pytest.fixture
def history_repo(engine: Engine) -> HistoryRepository:
    return HistoryRepository(engine)


@pytest.fixture
def case_repo(
    engine: Engine,
    history_repo: HistoryRepository,
    audit_latch: AuditFailureLatch,
) -> CaseRepository:
    return CaseRepository(engine, history_repo=history_repo, audit_failure_latch=audit_latch)


@pytest.fixture
def status_repo(engine: Engine) -> StatusRepository:
    return StatusRepository(engine)


@pytest.fixture
def column_meta_repo(engine: Engine) -> ColumnMetaRepository:
    return ColumnMetaRepository(engine)


@pytest.fixture
def settings_repo(engine: Engine) -> SettingsStorageRepository:
    return SettingsStorageRepository(engine)


@pytest.fixture
def search_repo(engine: Engine) -> SearchRepository:
    return SearchRepository(engine)


def _make_audit_context(scope: str = 'workspace1', actor: str = 'alice') -> AuditContext:
    """Helper to construct an AuditContext via Phase 2 IdentityContext."""
    del actor  # placeholder for future override
    from configuration.identity import AuditContext, IdentityContext
    from configuration.role.default_profiles import Role

    identity = IdentityContext.from_system(
        scope=scope, job_name='test', run_id='001', role=Role.STANDALONE
    )
    return AuditContext.from_identity(identity, operation='test.operation')


@pytest.fixture
def audit_ctx() -> AuditContext:
    return _make_audit_context()


@pytest.fixture
def status_id(status_repo: StatusRepository) -> int:
    """Default status_meta row used by case-write tests."""
    return status_repo.add(scope='workspace1', name='Active', color=None, sort_order=0)
