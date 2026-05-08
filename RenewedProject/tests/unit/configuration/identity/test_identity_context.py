"""Tests for ``configuration.identity`` package — IdentityContext + AuditContext."""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from configuration.errors import (
    ActorSanitizationError,
    InvalidScopeError,
)
from configuration.identity import (
    ActorKind,
    AuditContext,
    DefaultIdentityContextProvider,
    IdentityContext,
    IdentityContextProvider,
    IdentitySource,
)
from configuration.role import STANDALONE_PROFILE, Role

# -------------------------------------------------------------------- #
# IdentityContext basic construction
# -------------------------------------------------------------------- #


def _make_identity(**overrides):
    base = dict(
        actor='alice@example.com',
        actor_kind=ActorKind.USER,
        scope='trademarks',
        ip='192.168.1.10',
        request_id='req-1',
        correlation_id='corr-1',
        role=Role.SERVER,
    )
    base.update(overrides)
    return IdentityContext(**base)


def test_identity_construction():
    ic = _make_identity()
    assert ic.actor == 'alice@example.com'
    assert ic.actor_kind is ActorKind.USER
    assert ic.scope == 'trademarks'
    assert ic.role is Role.SERVER


def test_identity_is_frozen():
    ic = _make_identity()
    with pytest.raises(Exception):  # ValidationError or AttributeError
        ic.actor = 'other'  # type: ignore[misc]


def test_actor_field_replaces_legacy_user_field():
    """Phase 2 D-05: field is named `actor` not `user` per Batch 7."""
    ic = _make_identity()
    assert hasattr(ic, 'actor')
    assert not hasattr(ic, 'user')


def test_actor_kind_enum_values():
    assert ActorKind.USER.value == 'user'
    assert ActorKind.SYSTEM.value == 'system'
    assert ActorKind.SCHEDULER.value == 'scheduler'
    assert ActorKind.RPC_CALLER.value == 'rpc_caller'
    assert ActorKind.API_TOKEN.value == 'api_token'
    assert ActorKind.MAINTENANCE.value == 'maintenance'


def test_correlation_id_required():
    """Per Batch 7 / Architecture §6.4.1: correlation_id REQUIRED."""
    with pytest.raises(Exception):
        _make_identity(correlation_id='')


def test_request_id_required():
    with pytest.raises(Exception):
        _make_identity(request_id='')


def test_scope_required():
    with pytest.raises(Exception):
        _make_identity(scope='')


# -------------------------------------------------------------------- #
# Actor sanitization
# -------------------------------------------------------------------- #


def test_actor_strips_whitespace():
    ic = _make_identity(actor='  alice  ')
    assert ic.actor == 'alice'


def test_actor_rejects_control_chars():
    with pytest.raises((ActorSanitizationError, Exception)):
        _make_identity(actor='evil\x00user')


def test_actor_rejects_path_separators():
    with pytest.raises((ActorSanitizationError, Exception)):
        _make_identity(actor='evil/path')


def test_actor_rejects_too_long():
    with pytest.raises((ActorSanitizationError, Exception)):
        _make_identity(actor='x' * 300)


def test_actor_rejects_empty_after_strip():
    with pytest.raises((ActorSanitizationError, Exception)):
        _make_identity(actor='   ')


# -------------------------------------------------------------------- #
# IP validation
# -------------------------------------------------------------------- #


def test_ip_accepts_ipv4():
    ic = _make_identity(ip='10.0.0.1')
    assert ic.ip == '10.0.0.1'


def test_ip_accepts_ipv6():
    ic = _make_identity(ip='2001:db8::1')
    assert ic.ip == '2001:db8::1'


def test_ip_accepts_none():
    ic = _make_identity(ip=None)
    assert ic.ip is None


def test_ip_rejects_invalid():
    with pytest.raises(Exception):
        _make_identity(ip='not.an.ip')


# -------------------------------------------------------------------- #
# Factories
# -------------------------------------------------------------------- #


def test_from_communication_defaults_correlation_to_request_id():
    ic = IdentityContext.from_communication(
        actor='alice',
        actor_kind=ActorKind.USER,
        scope='trademarks',
        ip='10.0.0.1',
        request_id='req-abc',
        correlation_id=None,
        role=Role.SERVER,
    )
    assert ic.correlation_id == 'req-abc'
    assert ic.source is IdentitySource.RPC


def test_from_communication_uses_explicit_correlation_id():
    ic = IdentityContext.from_communication(
        actor='alice',
        actor_kind=ActorKind.USER,
        scope='trademarks',
        ip='10.0.0.1',
        request_id='req-abc',
        correlation_id='corr-xyz',
        role=Role.SERVER,
    )
    assert ic.correlation_id == 'corr-xyz'


def test_from_system_deterministic_correlation_id():
    ic = IdentityContext.from_system(
        scope='trademarks',
        job_name='auto_backup',
        run_id='2026-05-07T12:00',
        role=Role.SERVER,
    )
    assert ic.actor == 'SYSTEM'
    assert ic.actor_kind is ActorKind.SYSTEM
    assert ic.ip is None
    assert ic.request_id == 'system:auto_backup:2026-05-07T12:00'
    assert ic.correlation_id == ic.request_id
    assert ic.source is IdentitySource.SYSTEM


def test_from_system_with_scheduler_kind():
    ic = IdentityContext.from_system(
        scope='trademarks',
        job_name='scheduler_tick',
        run_id='42',
        role=Role.SERVER,
        actor_kind=ActorKind.SCHEDULER,
        source=IdentitySource.SCHEDULER,
    )
    assert ic.actor_kind is ActorKind.SCHEDULER
    assert ic.source is IdentitySource.SCHEDULER


# -------------------------------------------------------------------- #
# Validation against role profile
# -------------------------------------------------------------------- #


def test_validate_against_role_profile_accepts_allowed_scope():
    ic = _make_identity(scope='trademarks')
    ic.validate_against_role_profile(STANDALONE_PROFILE)  # no raise


def test_validate_against_role_profile_rejects_unknown_scope():
    ic = _make_identity(scope='not_a_real_scope')
    with pytest.raises(InvalidScopeError):
        ic.validate_against_role_profile(STANDALONE_PROFILE)


def test_validate_against_role_profile_allows_wildcard():
    """Per §6.4.1: '*' allowed only via explicit caller intent."""
    ic = _make_identity(scope='*')
    # Wildcard bypasses allowed_scopes check.
    ic.validate_against_role_profile(STANDALONE_PROFILE)


# -------------------------------------------------------------------- #
# AuditContext canonical from_identity
# -------------------------------------------------------------------- #


def test_audit_context_from_identity_copies_six_fields():
    ic = _make_identity()
    ac = AuditContext.from_identity(ic, operation='case.create')
    assert ac.actor == ic.actor
    assert ac.actor_kind is ic.actor_kind
    assert ac.ip == ic.ip
    assert ac.scope == ic.scope
    assert ac.correlation_id == ic.correlation_id
    assert ac.request_id == ic.request_id


def test_audit_context_does_not_carry_source_or_role():
    ic = _make_identity()
    ac = AuditContext.from_identity(ic, operation='case.create')
    # AuditContext intentionally lacks source / role / token_id per Batch 7.
    assert not hasattr(ac, 'source')
    assert not hasattr(ac, 'role')
    assert not hasattr(ac, 'token_id')


def test_audit_context_is_frozen():
    ic = _make_identity()
    ac = AuditContext.from_identity(ic, operation='x')
    with pytest.raises(Exception):
        ac.actor = 'other'  # type: ignore[misc]


def test_audit_context_no_from_communication_context_constructor():
    """Per Database §12.1.8 + RCG-003 / F-013: forbidden constructor REMOVED."""
    assert not hasattr(AuditContext, 'from_communication_context')


def test_audit_context_no_from_context_var_constructor():
    """Per Database §12.1.8 + RCG-003 / F-013: forbidden constructor REMOVED."""
    assert not hasattr(AuditContext, 'from_context_var')


# -------------------------------------------------------------------- #
# IdentityContextProvider
# -------------------------------------------------------------------- #


def test_default_provider_satisfies_protocol():
    provider = DefaultIdentityContextProvider()
    assert isinstance(provider, IdentityContextProvider)


def test_default_provider_from_communication():
    provider = DefaultIdentityContextProvider()
    ic = provider.from_communication(
        actor='alice',
        actor_kind=ActorKind.USER,
        scope='trademarks',
        ip='10.0.0.1',
        request_id='req-1',
        correlation_id=None,
        role=Role.SERVER,
    )
    assert ic.actor == 'alice'
    assert ic.correlation_id == 'req-1'


def test_default_provider_from_system():
    provider = DefaultIdentityContextProvider()
    ic = provider.from_system(
        scope='trademarks',
        job_name='job',
        run_id='run-1',
        role=Role.SERVER,
    )
    assert ic.actor == 'SYSTEM'


# -------------------------------------------------------------------- #
# Hypothesis property tests
# -------------------------------------------------------------------- #


_SAFE_ACTOR_ALPHABET = st.characters(
    min_codepoint=33,
    max_codepoint=126,
    blacklist_characters='/\\<>|*?";',
)


@settings(max_examples=20, suppress_health_check=[HealthCheck.too_slow])
@given(st.text(min_size=1, max_size=200, alphabet=_SAFE_ACTOR_ALPHABET))
def test_hypothesis_actor_accepts_safe_characters(value: str) -> None:
    """Hypothesis: any printable ASCII string without forbidden chars is accepted."""
    ic = _make_identity(actor=value)
    # The value may have whitespace stripped at boundary.
    assert ic.actor == value.strip() or ic.actor.startswith(value.strip()[:1])
