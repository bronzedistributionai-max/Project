"""Tests for Phase 6 Step 2 — service-level identity context.

Per Phase 6 ``02_decisions_log.md`` D-02 + D-06.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from configuration.identity import (
    ActorKind,
    AuditContext,
    IdentityContext,
)
from configuration.role.default_profiles import Role
from services.identity import (
    ServiceIdentityContext,
    from_phase2_identity,
)


def _make_phase2_identity() -> IdentityContext:
    return IdentityContext(
        actor='alice',
        actor_kind=ActorKind.USER,
        scope='workspace1',
        ip='10.0.0.1',
        request_id='r-1',
        correlation_id='c-1',
        role=Role.STANDALONE,
        token_id=None,
        source=None,
    )


def _make_phase2_audit() -> AuditContext:
    return AuditContext(
        actor='alice',
        actor_kind=ActorKind.USER,
        ip='10.0.0.1',
        scope='workspace1',
        correlation_id='c-1',
        request_id='r-1',
    )


class TestServiceIdentityContext:
    def test_construction_explicit(self) -> None:
        audit = _make_phase2_audit()
        ctx = ServiceIdentityContext(
            scope='workspace1',
            actor='alice',
            actor_kind='user',
            role_name='standalone',
            correlation_id='c-1',
            request_id='r-1',
            audit_context=audit,
        )
        assert ctx.scope == 'workspace1'
        assert ctx.actor == 'alice'
        assert ctx.role_name == 'standalone'

    def test_is_frozen(self) -> None:
        audit = _make_phase2_audit()
        ctx = ServiceIdentityContext(
            scope='workspace1',
            actor='alice',
            actor_kind='user',
            role_name='standalone',
            correlation_id='c-1',
            request_id='r-1',
            audit_context=audit,
        )
        with pytest.raises(FrozenInstanceError):
            ctx.scope = 'workspace2'  # type: ignore[misc]


class TestFromPhase2Identity:
    def test_round_trip(self) -> None:
        identity = _make_phase2_identity()
        audit = _make_phase2_audit()
        ctx = from_phase2_identity(identity, audit)
        assert ctx.scope == identity.scope
        assert ctx.actor == identity.actor
        assert ctx.actor_kind == 'user'
        assert ctx.role_name == 'standalone'
        assert ctx.correlation_id == identity.correlation_id
        assert ctx.request_id == identity.request_id
        assert ctx.audit_context is audit
