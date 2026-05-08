"""Tests for ``FailureClassifier`` + ``FailureCategory`` enum."""

from __future__ import annotations

import pytest
from hypothesis import given, settings

from shared_primitives.contracts.errors import OperationCancelledError
from shared_primitives.reliability import (
    DefaultFailureClassifier,
    FailureCategory,
    FailureClassifier,
)
from tests._strategies.shared_primitives import failure_category_strategy

# -------------------------------------------------------------------- #
# FailureCategory enum (16 values per Architecture §13.1)
# -------------------------------------------------------------------- #


def test_failure_category_has_16_values():
    """RCG-001 / F-001: 16-value enum (NOT 7-value FailureClass)."""
    assert len(list(FailureCategory)) == 16


def test_failure_category_canonical_names():
    """Each value name matches Architecture §13.1 verbatim."""
    expected = {
        'TRANSIENT_IO',
        'PERMANENT_IO',
        'NETWORK_UNAVAILABLE',
        'SHARE_UNREACHABLE',
        'TIMEOUT',
        'AUTHENTICATION_FAILED',
        'AUTHORIZATION_FAILED',
        'VALIDATION_ERROR',
        'BUSINESS_RULE_REJECTED',
        'DATABASE_TRANSIENT',
        'DATABASE_CONSTRAINT',
        'SERIALIZATION_FAILURE',
        'DEADLOCK',
        'CONFIGURATION_INVALID',
        'SECRET_UNAVAILABLE',
        'UNKNOWN',
    }
    actual = {member.name for member in FailureCategory}
    assert actual == expected


@settings(max_examples=20)
@given(failure_category_strategy())
def test_failure_category_values_are_lowercase(value: FailureCategory) -> None:
    assert value.value == value.name.lower()


# -------------------------------------------------------------------- #
# Classifier — typed exception → category mapping
# -------------------------------------------------------------------- #


def test_classifier_implements_protocol():
    classifier = DefaultFailureClassifier()
    assert isinstance(classifier, FailureClassifier)


def test_classifier_returns_unknown_for_unknown_exception():
    classifier = DefaultFailureClassifier()

    class _UnknownException(Exception):
        pass

    assert classifier.classify(_UnknownException()) is FailureCategory.UNKNOWN


def test_classifier_classifies_operation_cancelled_as_unknown():
    classifier = DefaultFailureClassifier()
    exc = OperationCancelledError('user pressed cancel')
    assert classifier.classify(exc) is FailureCategory.UNKNOWN


def test_classifier_classifies_keyboard_interrupt_as_unknown():
    classifier = DefaultFailureClassifier()
    assert classifier.classify(KeyboardInterrupt()) is FailureCategory.UNKNOWN


def test_classifier_classifies_timeout_error_as_timeout():
    classifier = DefaultFailureClassifier()
    assert classifier.classify(TimeoutError('timed out')) is FailureCategory.TIMEOUT


def test_classifier_classifies_permission_error_as_transient_io():
    classifier = DefaultFailureClassifier()
    assert classifier.classify(PermissionError('denied')) is FailureCategory.TRANSIENT_IO


def test_classifier_classifies_oserror_with_transient_winerror_as_transient_io():
    """OSError with a known-transient SMB winerror → TRANSIENT_IO."""
    classifier = DefaultFailureClassifier()
    err = OSError(64, 'ERROR_NETNAME_DELETED')
    if hasattr(err, 'winerror'):
        # winerror is set on Windows; mimic the structure for the test.
        err.winerror = 64  # type: ignore[attr-defined]
    assert classifier.classify(err) is FailureCategory.TRANSIENT_IO


def test_classifier_classifies_oserror_unknown_winerror_as_permanent_io():
    classifier = DefaultFailureClassifier()
    err = OSError(2, 'no such file')  # ENOENT — not in transient set
    assert classifier.classify(err) is FailureCategory.PERMANENT_IO


# -------------------------------------------------------------------- #
# AuthenticationError → AUTHENTICATION_FAILED (Batch 10 invariant)
# -------------------------------------------------------------------- #


def test_classifier_authentication_error_maps_to_authentication_failed():
    """RCG-001 / F-007: Batch 10 invariant — auth bypasses breaker by name."""
    classifier = DefaultFailureClassifier()

    class AuthenticationError(Exception):
        pass

    assert (
        classifier.classify(AuthenticationError('revoked token'))
        is FailureCategory.AUTHENTICATION_FAILED
    )


def test_classifier_authorization_denied_maps_to_authorization_failed():
    classifier = DefaultFailureClassifier()

    class AuthorizationDeniedError(Exception):
        pass

    assert (
        classifier.classify(AuthorizationDeniedError('forbidden'))
        is FailureCategory.AUTHORIZATION_FAILED
    )


def test_classifier_validation_error_maps_to_validation_error():
    classifier = DefaultFailureClassifier()

    class ValidationError(Exception):
        pass

    assert classifier.classify(ValidationError('bad input')) is FailureCategory.VALIDATION_ERROR


# -------------------------------------------------------------------- #
# register_type_mapping
# -------------------------------------------------------------------- #


def test_register_type_mapping_adds_new_binding():
    classifier = DefaultFailureClassifier()

    class _CustomError(Exception):
        pass

    classifier.register_type_mapping('_CustomError', FailureCategory.SHARE_UNREACHABLE)
    assert classifier.classify(_CustomError()) is FailureCategory.SHARE_UNREACHABLE


def test_register_type_mapping_rejects_conflicting_rebind():
    classifier = DefaultFailureClassifier()
    # ``AuthenticationError`` is already mapped to AUTHENTICATION_FAILED.
    with pytest.raises(ValueError):
        classifier.register_type_mapping('AuthenticationError', FailureCategory.UNKNOWN)
