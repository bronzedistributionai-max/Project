"""Tests for Sub-phase 6c MaintenanceService (Step 15).

Per Phase 6 ``02_decisions_log.md`` D-02 + D-06 +
Manifest §4.14 (DR drill = MaintenanceService — TW-01).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from business_logic.contracts.clock import FrozenClockProvider
from services.application import MaintenanceService
from services.contracts.backup import BackupResult
from services.identity import ServiceIdentityContext
from services.results import ServiceFailure, ServiceSuccess


class _StubBackupPort:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.create_calls = 0
        self.restore_calls: list[tuple[str, bool]] = []

    def create_backup(self, *, scope: str | None) -> BackupResult:
        self.create_calls += 1
        if self.fail:
            raise RuntimeError('disk full')
        return BackupResult(
            backup_id='b-1',
            size_bytes=1024,
            completed_at=datetime.now(UTC),
            location='/backups/b-1.dump',
        )

    def restore_backup(self, *, backup_id: str, dry_run: bool) -> bool:
        self.restore_calls.append((backup_id, dry_run))
        if self.fail:
            raise RuntimeError('checksum mismatch')
        return True

    def list_backups(self, *, scope: str | None):
        return []

    def prune(self, *, retention_count: int) -> int:
        return 0


class _StubCaseRepo:
    def __init__(self) -> None:
        self.purge_calls: list[tuple[int, str | None]] = []

    def insert(self, **kwargs: Any) -> int:
        return 0

    def update(self, *args: Any, **kwargs: Any) -> int:
        return 0

    def delete_soft(self, *args: Any, **kwargs: Any) -> Any:
        pass

    def restore(self, *args: Any, **kwargs: Any) -> bool:
        return False

    def get(self, *args: Any, **kwargs: Any) -> Any:
        return None

    def get_or_raise(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    def find(self, *args: Any, **kwargs: Any) -> list:
        return []

    def mark_notified_batch(self, *args: Any, **kwargs: Any) -> int:
        return 0

    def batch_update(self, *args: Any, **kwargs: Any) -> int:
        return 0

    def purge_tombstones(self, retention_days: int, *, scope: str | None) -> int:
        self.purge_calls.append((retention_days, scope))
        return 7


class _StubNotifStateRepo:
    def __init__(self) -> None:
        self.reset_calls = 0

    def get_notification_state(self, case_id: int, *, scope: str):
        return (0, None)

    def reset_notified_today(self, *, scope: str | None) -> int:
        self.reset_calls += 1
        return 42


class _StubFileService:
    """Minimal stub for FileService.cleanup_orphaned_folders."""

    class _Result:
        deleted_count = 3

    def cleanup_orphaned_folders(self, known_ids):
        return _StubFileService._Result()


class _CollectingPublisher:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    def publish(self, name, payload, *, scope, correlation_id=None):
        self.events.append((name, dict(payload)))


@pytest.fixture
def context() -> ServiceIdentityContext:
    return ServiceIdentityContext(
        scope='workspace1',
        actor='alice',
        actor_kind='user',
        role_name='standalone',
        correlation_id='c-1',
        request_id='r-1',
        audit_context=object(),
    )


@pytest.fixture
def clock() -> FrozenClockProvider:
    from datetime import date

    return FrozenClockProvider(anchor_date=date(2026, 5, 8))


def _make_service(
    *,
    backup: _StubBackupPort,
    cases: _StubCaseRepo,
    notif_state: _StubNotifStateRepo,
    files: _StubFileService,
    clock: FrozenClockProvider,
    publisher: _CollectingPublisher,
):
    return MaintenanceService(
        backup_port=backup,
        case_repository=cases,
        notification_state_repository=notif_state,
        file_service=files,
        clock=clock,
        event_publisher=publisher,
    )


class TestMaintenanceService:
    def test_run_backup_success(self, context, clock):
        backup = _StubBackupPort()
        publisher = _CollectingPublisher()
        svc = _make_service(
            backup=backup,
            cases=_StubCaseRepo(),
            notif_state=_StubNotifStateRepo(),
            files=_StubFileService(),
            clock=clock,
            publisher=publisher,
        )
        result = svc.run_backup(context)
        assert isinstance(result, ServiceSuccess)
        assert result.value.backup_id == 'b-1'
        names = [e[0] for e in publisher.events]
        # Per Phase 6 D-09: events use canonical EventNames values.
        assert 'backup.started' in names  # EventNames.BACKUP_STARTED
        assert 'backup.created' in names  # EventNames.BACKUP_CREATED

    def test_run_backup_failure(self, context, clock):
        backup = _StubBackupPort(fail=True)
        publisher = _CollectingPublisher()
        svc = _make_service(
            backup=backup,
            cases=_StubCaseRepo(),
            notif_state=_StubNotifStateRepo(),
            files=_StubFileService(),
            clock=clock,
            publisher=publisher,
        )
        result = svc.run_backup(context)
        assert isinstance(result, ServiceFailure)
        names = [e[0] for e in publisher.events]
        assert 'backup.started' in names
        assert 'backup.failed' in names

    def test_run_dr_drill_success(self, context, clock):
        backup = _StubBackupPort()
        publisher = _CollectingPublisher()
        svc = _make_service(
            backup=backup,
            cases=_StubCaseRepo(),
            notif_state=_StubNotifStateRepo(),
            files=_StubFileService(),
            clock=clock,
            publisher=publisher,
        )
        result = svc.run_dr_drill(backup_id='b-1', context=context)
        assert isinstance(result, ServiceSuccess)
        assert result.value is True
        # Verify dry_run=True (CRITICAL for DR drill — must not actually restore).
        assert backup.restore_calls == [('b-1', True)]

    def test_run_dr_drill_failure(self, context, clock):
        backup = _StubBackupPort(fail=True)
        publisher = _CollectingPublisher()
        svc = _make_service(
            backup=backup,
            cases=_StubCaseRepo(),
            notif_state=_StubNotifStateRepo(),
            files=_StubFileService(),
            clock=clock,
            publisher=publisher,
        )
        result = svc.run_dr_drill(backup_id='b-1', context=context)
        assert isinstance(result, ServiceFailure)
        names = [e[0] for e in publisher.events]
        # Per Phase 6 D-09: canonical EventNames.DR_DRILL_FAILED = 'dr_drill.failed'.
        assert 'dr_drill.failed' in names

    def test_purge_tombstones(self, context, clock):
        cases = _StubCaseRepo()
        publisher = _CollectingPublisher()
        svc = _make_service(
            backup=_StubBackupPort(),
            cases=cases,
            notif_state=_StubNotifStateRepo(),
            files=_StubFileService(),
            clock=clock,
            publisher=publisher,
        )
        result = svc.purge_tombstones(30, context)
        assert isinstance(result, ServiceSuccess)
        assert result.value == 7
        assert cases.purge_calls == [(30, 'workspace1')]
        names = [e[0] for e in publisher.events]
        assert 'deletions.purged' in names

    def test_reset_notified_today(self, context, clock):
        notif_state = _StubNotifStateRepo()
        publisher = _CollectingPublisher()
        svc = _make_service(
            backup=_StubBackupPort(),
            cases=_StubCaseRepo(),
            notif_state=notif_state,
            files=_StubFileService(),
            clock=clock,
            publisher=publisher,
        )
        result = svc.reset_notified_today(context)
        assert isinstance(result, ServiceSuccess)
        assert result.value == 42
        assert notif_state.reset_calls == 1
        names = [e[0] for e in publisher.events]
        assert 'midnight_reset.requested' in names

    def test_cleanup_orphaned_case_folders(self, context, clock):
        files = _StubFileService()
        svc = _make_service(
            backup=_StubBackupPort(),
            cases=_StubCaseRepo(),
            notif_state=_StubNotifStateRepo(),
            files=files,
            clock=clock,
            publisher=_CollectingPublisher(),
        )
        result = svc.cleanup_orphaned_case_folders(
            known_case_ids=frozenset({1, 2, 3}),
            context=context,
        )
        assert isinstance(result, ServiceSuccess)
        assert result.value == 3
