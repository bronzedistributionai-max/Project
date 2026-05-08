"""Tests for ``TimeoutPolicy`` + 13 named first-impl policies.

Critical invariants:
- 13 SCREAMING_SNAKE timeouts (RCG-001 / F-003).
- ``BACKUP_TIMEOUT = 120s`` preserved (F-015).
"""

from __future__ import annotations

import pytest

from shared_primitives.reliability import (
    NAMED_TIMEOUT_POLICIES,
    TimeoutPolicy,
    TimeoutPolicyRegistry,
    UnknownTimeoutPolicyError,
    get_default_timeout_policy_registry,
)


def test_named_timeout_policies_count_is_13():
    """RCG-001 / F-003: exactly 13 SCREAMING_SNAKE timeouts."""
    assert len(NAMED_TIMEOUT_POLICIES) == 13


def test_backup_timeout_preserves_f_015_120s():
    """F-015 invariant: BACKUP_TIMEOUT = 120s (NOT 60s as in the rejected draft)."""
    backup = next(p for p in NAMED_TIMEOUT_POLICIES if p.name == 'BACKUP_TIMEOUT')
    assert backup.timeout_seconds == 120.0
    assert backup.cancellation_supported is False
    assert backup.on_timeout_action == 'raise'


def test_named_timeout_policies_screaming_snake():
    for policy in NAMED_TIMEOUT_POLICIES:
        assert policy.name == policy.name.upper()


def test_named_timeout_policy_canonical_names():
    expected = {
        'BACKUP_TIMEOUT',
        'SHARE_PROBE_TIMEOUT',
        'SHARE_RECOVERY_PROBE_TIMEOUT',
        'STAGING_PROMOTE_TIMEOUT',
        'STAGING_HEARTBEAT_INTERVAL',
        'CLEANUP_STAGED_TIMEOUT',
        'CHANGE_LOG_POLL_TIMEOUT',
        'RPC_DEFAULT_TIMEOUT',
        'JOB_SHUTDOWN_TIMEOUT',
        'WORKER_POOL_DRAIN_TIMEOUT',
        'IMPORT_OVERALL_TIMEOUT',
        'EXPORT_OVERALL_TIMEOUT',
        'SECRET_FETCH_TIMEOUT',
    }
    actual = {p.name for p in NAMED_TIMEOUT_POLICIES}
    assert actual == expected


def test_import_export_overall_timeouts_are_user_cancelable():
    """IMPORT/EXPORT overall = None → user-cancelable."""
    imp = next(p for p in NAMED_TIMEOUT_POLICIES if p.name == 'IMPORT_OVERALL_TIMEOUT')
    exp = next(p for p in NAMED_TIMEOUT_POLICIES if p.name == 'EXPORT_OVERALL_TIMEOUT')
    assert imp.timeout_seconds is None
    assert exp.timeout_seconds is None
    assert imp.cancellation_supported is True
    assert exp.cancellation_supported is True


def test_change_log_poll_timeout_is_30s():
    """Preserves current 30s long-poll budget."""
    poll = next(p for p in NAMED_TIMEOUT_POLICIES if p.name == 'CHANGE_LOG_POLL_TIMEOUT')
    assert poll.timeout_seconds == 30.0


def test_timeout_policy_is_frozen():
    policy = NAMED_TIMEOUT_POLICIES[0]
    with pytest.raises((AttributeError, TypeError)):
        policy.timeout_seconds = 999  # type: ignore[misc]


# -------------------------------------------------------------------- #
# Registry
# -------------------------------------------------------------------- #


def test_registry_register_and_get():
    registry = TimeoutPolicyRegistry()
    policy = TimeoutPolicy(
        name='TEST',
        timeout_seconds=1.0,
        cancellation_supported=True,
        on_timeout_action='raise',
    )
    registry.register(policy)
    assert registry.get('TEST') is policy


def test_registry_unknown_policy_raises():
    registry = TimeoutPolicyRegistry()
    with pytest.raises(UnknownTimeoutPolicyError):
        registry.get('MISSING')


def test_registry_duplicate_registration_raises():
    registry = TimeoutPolicyRegistry()
    policy = NAMED_TIMEOUT_POLICIES[0]
    registry.register(policy)
    with pytest.raises(ValueError):
        registry.register(policy)


def test_default_registry_contains_all_13_policies():
    registry = get_default_timeout_policy_registry()
    for policy in NAMED_TIMEOUT_POLICIES:
        assert registry.has(policy.name)


def test_default_registry_is_singleton():
    a = get_default_timeout_policy_registry()
    b = get_default_timeout_policy_registry()
    assert a is b
