"""Tests for Phase 6 Step 2 — Protocol contracts (structural fit).

Per Phase 6 ``02_decisions_log.md`` D-02 + D-06.

The contracts are ``typing.Protocol``s; Phase 4 / Phase 1 / Phase 9 supply
concrete implementations. These tests verify that runtime structural-fit
``isinstance`` checks work as expected for the ``@runtime_checkable``
protocols.
"""

from __future__ import annotations

from dataclasses import dataclass

from services.contracts import (
    BackupPort,
    BackupResult,
    BreakerRegistry,
    CircuitBreakerHandle,
    EventPublisher,
    FailureClassifier,
    RetryExecutor,
    TimeoutPolicy,
)

# ----------------------------------------------------------------- #
# EventPublisher
# ----------------------------------------------------------------- #


class TestEventPublisherProtocol:
    def test_minimal_implementor_satisfies(self) -> None:
        class _Pub:
            def publish(self, name, payload, *, scope, correlation_id=None):
                pass

        pub = _Pub()
        assert isinstance(pub, EventPublisher)

    def test_missing_method_does_not_satisfy(self) -> None:
        class _Bad:
            pass

        assert not isinstance(_Bad(), EventPublisher)


# ----------------------------------------------------------------- #
# Reliability Protocols
# ----------------------------------------------------------------- #


class TestReliabilityProtocols:
    def test_failure_classifier_protocol(self) -> None:
        class _C:
            def classify(self, exc):
                return 'retryable_transient'

        assert isinstance(_C(), FailureClassifier)

    def test_circuit_breaker_handle_protocol(self) -> None:
        class _H:
            @property
            def name(self):
                return 'database.write'

            @property
            def is_open(self):
                return False

        assert isinstance(_H(), CircuitBreakerHandle)

    def test_breaker_registry_protocol(self) -> None:
        class _R:
            def get(self, name):
                class _H:
                    @property
                    def name(self):
                        return name

                    @property
                    def is_open(self):
                        return False

                return _H()

        assert isinstance(_R(), BreakerRegistry)

    def test_retry_executor_protocol(self) -> None:
        class _E:
            def run(self, operation, *, classify=None, breaker=None):
                return operation()

        assert isinstance(_E(), RetryExecutor)

    def test_timeout_policy_protocol(self) -> None:
        class _T:
            def timeout_seconds_for(self, operation_name):
                return 30.0

        assert isinstance(_T(), TimeoutPolicy)


# ----------------------------------------------------------------- #
# BackupPort + BackupResult
# ----------------------------------------------------------------- #


class TestBackupContracts:
    def test_backup_port_protocol(self) -> None:
        from datetime import datetime

        class _B:
            def create_backup(self, *, scope):
                return BackupResult(
                    backup_id='b-1',
                    size_bytes=1024,
                    completed_at=datetime.now(),
                    location='/backups/b-1.dump',
                )

            def restore_backup(self, *, backup_id, dry_run):
                return True

            def list_backups(self, *, scope):
                return []

            def prune(self, *, retention_count):
                return 0

        assert isinstance(_B(), BackupPort)

    def test_backup_result_is_frozen(self) -> None:
        from dataclasses import FrozenInstanceError
        from datetime import datetime

        import pytest as _pytest

        result = BackupResult(
            backup_id='b-1',
            size_bytes=1024,
            completed_at=datetime.now(),
            location='/backups/b-1.dump',
        )
        with _pytest.raises(FrozenInstanceError):
            result.size_bytes = 0  # type: ignore[misc]


# ----------------------------------------------------------------- #
# Re-export of BL ClockProvider
# ----------------------------------------------------------------- #


class TestClockReexport:
    def test_clock_provider_reexported_from_bl(self) -> None:
        from business_logic.contracts.clock import ClockProvider as BLClockProto
        from services.contracts import ClockProvider as ServicesClockProto

        # Same Protocol object — re-export, not a redefinition.
        assert ServicesClockProto is BLClockProto


# ----------------------------------------------------------------- #
# Repository Protocol (light structural sanity)
# ----------------------------------------------------------------- #


class TestRepositoryProtocols:
    def test_status_repository_minimal_impl(self) -> None:
        from services.contracts import StatusRepository

        @dataclass
        class _StubStatusDTO:
            id: int = 1
            scope: str = 'workspace1'
            name: str = 'Pending'
            color: str | None = None
            sort_order: int = 0
            from datetime import datetime

            created_at: datetime = None  # type: ignore[assignment]
            updated_at: datetime = None  # type: ignore[assignment]
            deleted_at: datetime | None = None

        class _Repo:
            def add(self, *, scope, name, color, sort_order):
                return 1

            def update(self, status_id, *, name, color, sort_order):
                return True

            def delete(self, status_id):
                return True

            def get(self, status_id):
                return None

            def get_or_raise(self, status_id):
                raise NotImplementedError

            def find_all(self, *, scope, include_deleted):
                return []

        # Protocol only checks attribute presence, not signatures.
        assert isinstance(_Repo(), StatusRepository)
