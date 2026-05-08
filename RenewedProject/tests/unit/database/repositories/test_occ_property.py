"""Hypothesis property tests for OCC + tombstone exclusion + generation guard.

Per Phase 4 §6.4 acceptance + D-21 + I21 baseline + Audit Fix R-02
(per-sample scope isolation so Hypothesis-cached samples don't trip the
column_meta UNIQUE partial index when re-shrinking).
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from database.errors import OptimisticLockError

if TYPE_CHECKING:
    from configuration.identity import AuditContext
    from database.repositories import (
        CaseRepository,
        ColumnMetaRepository,
    )


# ─────────────────────────────────────────────────────────────────────
# OCC property: exactly-1 of N updates with same expected version succeeds.
# ─────────────────────────────────────────────────────────────────────


@given(num_attempts=st.integers(min_value=2, max_value=10))
@settings(
    max_examples=8,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
    deadline=None,
)
def test_occ_only_one_succeeds_property(
    num_attempts: int,
    case_repo: CaseRepository,
    audit_ctx: AuditContext,
    status_id: int,
) -> None:
    """``num_attempts`` updates with same expected_version → 1 succeeds, rest raise."""
    # Per-sample unique scope so the conftest's between-test TRUNCATE +
    # Hypothesis' multiple samples per invocation don't collide on row state.
    sample_scope = f'occ_sample_{uuid.uuid4().hex[:12]}'
    cid = case_repo.insert(
        scope=sample_scope,
        status_id=status_id,
        user_fields={},
        deadline=None,
        audit_ctx=audit_ctx,
    )
    successes = 0
    for _ in range(num_attempts):
        try:
            case_repo.update(
                cid,
                expected_version=1,
                fields={'status_id': status_id},
                audit_ctx=audit_ctx,
            )
            successes += 1
        except OptimisticLockError:
            pass
    assert successes == 1


# ─────────────────────────────────────────────────────────────────────
# Tombstone exclusion property.
# ─────────────────────────────────────────────────────────────────────


@given(
    num_alive=st.integers(min_value=0, max_value=5),
    num_dead=st.integers(min_value=0, max_value=5),
)
@settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
    deadline=None,
)
def test_tombstone_exclusion_property(
    num_alive: int,
    num_dead: int,
    case_repo: CaseRepository,
    audit_ctx: AuditContext,
    status_id: int,
) -> None:
    """Tombstoned rows MUST NOT appear in ``find(include_deleted=False)``."""
    sample_scope = f'tomb_sample_{uuid.uuid4().hex[:12]}'
    alive_ids: list[int] = []
    dead_ids: list[int] = []
    for _ in range(num_alive):
        cid = case_repo.insert(
            scope=sample_scope,
            status_id=status_id,
            user_fields={},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        alive_ids.append(cid)
    for _ in range(num_dead):
        cid = case_repo.insert(
            scope=sample_scope,
            status_id=status_id,
            user_fields={},
            deadline=None,
            audit_ctx=audit_ctx,
        )
        case_repo.delete_soft(cid, expected_version=1, audit_ctx=audit_ctx)
        dead_ids.append(cid)
    rows = case_repo.find(scope=sample_scope)
    visible_ids = {r.id for r in rows}
    for cid in dead_ids:
        assert cid not in visible_ids
    for cid in alive_ids:
        assert cid in visible_ids


# ─────────────────────────────────────────────────────────────────────
# Generation guard property: every metadata mutation increments the
# generation counter strictly.
#
# Audit Fix R-02: each Hypothesis sample uses a unique per-sample scope so
# duplicate ``field_name`` values across samples land in disjoint scopes
# and don't trip the (scope, field_name) partial UNIQUE index.
# ─────────────────────────────────────────────────────────────────────


@given(
    field_names=st.lists(
        st.text(
            alphabet='abcdefghijklmnopqrstuvwxyz_',
            min_size=1,
            max_size=20,
        ),
        min_size=1,
        max_size=5,
        unique=True,
    )
)
@settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
    deadline=None,
)
def test_generation_strictly_increases_property(
    field_names: list[str],
    column_meta_repo: ColumnMetaRepository,
) -> None:
    last_gen = 0
    # Per-sample unique scope (Audit Fix R-02). Avoids the failure mode where
    # Hypothesis caches a falsifying example like `['_']` and re-runs the
    # same field_name in the same scope across samples → UNIQUE trip.
    sample_scope = f'guard_test_{uuid.uuid4().hex[:12]}'
    for name in field_names:
        gen = column_meta_repo.add_field(scope=sample_scope, field_name=name, data_type='text')
        assert gen > last_gen
        last_gen = gen
