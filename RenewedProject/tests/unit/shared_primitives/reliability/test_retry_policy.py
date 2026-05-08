"""Tests for ``RetryPolicy`` + 11 named first-impl policies."""

from __future__ import annotations

import pytest

from shared_primitives.reliability import (
    NAMED_RETRY_POLICIES,
    FailureCategory,
    RetryPolicy,
    RetryPolicyRegistry,
    UnknownRetryPolicyError,
    get_default_retry_policy_registry,
)

# -------------------------------------------------------------------- #
# 11 first-impl named policies (RCG-001 / F-002)
# -------------------------------------------------------------------- #


def test_named_retry_policies_count_is_11():
    """RCG-001 / F-002 reconciliation: exactly 11 SCREAMING_SNAKE policies."""
    assert len(NAMED_RETRY_POLICIES) == 11


def test_named_retry_policies_use_screaming_snake_names():
    """All 11 names are uppercase + underscores (canonical per Architecture §12.1)."""
    for policy in NAMED_RETRY_POLICIES:
        assert policy.name == policy.name.upper(), f'{policy.name!r} must be SCREAMING_SNAKE'
        assert '_' in policy.name or policy.name == 'NO_RETRY'


def test_named_retry_policy_canonical_names():
    """Exhaustive list of the 11 canonical policy names."""
    expected = {
        'SMB_FILE_OPERATION_RETRY',
        'UPLOAD_STAGING_RETRY',
        'ATOMIC_FILE_REPLACE_RETRY',
        'EXPORT_WRITE_RETRY',
        'IMPORT_FTS_RETRY',
        'SCHEDULER_RESCHEDULE_RETRY',
        'COMMUNICATION_REQUEST_RETRY',
        'DEAD_LETTER_DISPATCH_RETRY',
        'BACKUP_RETRY',
        'DB_TRANSIENT_RETRY',
        'NO_RETRY',
    }
    actual = {p.name for p in NAMED_RETRY_POLICIES}
    assert actual == expected


def test_smb_file_operation_retry_preserves_issue_016_pattern():
    """Issue 016 pattern: 3 attempts at 0.2/0.4/0.8s with jitter."""
    smb = next(p for p in NAMED_RETRY_POLICIES if p.name == 'SMB_FILE_OPERATION_RETRY')
    assert smb.max_attempts == 3
    assert smb.backoff_strategy == 'exponential_jitter'
    assert smb.base_delay_seconds == 0.2
    assert smb.max_delay_seconds == 0.8


def test_backup_retry_overall_budget_120_seconds():
    """F-015 invariant: BACKUP_RETRY overall budget = 120 s."""
    backup = next(p for p in NAMED_RETRY_POLICIES if p.name == 'BACKUP_RETRY')
    assert backup.overall_budget_seconds == 120.0


def test_no_retry_all_categories_non_retryable():
    """``NO_RETRY`` makes every category non-retryable."""
    no_retry = next(p for p in NAMED_RETRY_POLICIES if p.name == 'NO_RETRY')
    assert no_retry.max_attempts == 1
    assert no_retry.retryable_categories == frozenset()
    assert no_retry.non_retryable_categories == frozenset(FailureCategory)


def test_communication_request_retry_breaker_name():
    """COMMUNICATION_REQUEST_RETRY references comm.rpc_default breaker."""
    comm = next(p for p in NAMED_RETRY_POLICIES if p.name == 'COMMUNICATION_REQUEST_RETRY')
    assert comm.breaker_name == 'comm.rpc_default'


def test_db_transient_retry_retryable_categories():
    """DB_TRANSIENT_RETRY retries DATABASE_TRANSIENT + SERIALIZATION_FAILURE + DEADLOCK."""
    db = next(p for p in NAMED_RETRY_POLICIES if p.name == 'DB_TRANSIENT_RETRY')
    expected = frozenset(
        {
            FailureCategory.DATABASE_TRANSIENT,
            FailureCategory.SERIALIZATION_FAILURE,
            FailureCategory.DEADLOCK,
        }
    )
    assert db.retryable_categories == expected


def test_retry_policy_is_frozen():
    policy = NAMED_RETRY_POLICIES[0]
    with pytest.raises((AttributeError, TypeError)):
        policy.max_attempts = 99  # type: ignore[misc]


def test_retry_policy_requires_idempotent_default_true():
    """Default ``requires_idempotent`` is True (per Blueprint §16.1)."""
    for policy in NAMED_RETRY_POLICIES:
        assert policy.requires_idempotent is True


# -------------------------------------------------------------------- #
# RetryPolicyRegistry
# -------------------------------------------------------------------- #


def test_registry_register_and_get():
    registry = RetryPolicyRegistry()
    policy = RetryPolicy(
        name='TEST_POLICY',
        max_attempts=2,
        backoff_strategy='fixed',
        base_delay_seconds=0.1,
        max_delay_seconds=0.1,
        timeout_per_attempt_name=None,
        overall_budget_seconds=None,
        retryable_categories=frozenset({FailureCategory.TRANSIENT_IO}),
        non_retryable_categories=frozenset(),
    )
    registry.register(policy)
    assert registry.get('TEST_POLICY') is policy


def test_registry_unknown_policy_raises():
    registry = RetryPolicyRegistry()
    with pytest.raises(UnknownRetryPolicyError):
        registry.get('MISSING')


def test_registry_duplicate_registration_raises():
    registry = RetryPolicyRegistry()
    policy = NAMED_RETRY_POLICIES[0]
    registry.register(policy)
    with pytest.raises(ValueError):
        registry.register(policy)


def test_default_registry_contains_all_11_policies():
    registry = get_default_retry_policy_registry()
    for policy in NAMED_RETRY_POLICIES:
        assert registry.has(policy.name)


def test_default_registry_is_singleton():
    a = get_default_retry_policy_registry()
    b = get_default_retry_policy_registry()
    assert a is b
