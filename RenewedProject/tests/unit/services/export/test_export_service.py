"""Tests for Sub-phase 6d ExportApplicationService (Step 17).

Per Phase 6 ``02_decisions_log.md`` D-02 + D-06 + Architecture §6.12.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import pytest

from business_logic.contracts.clock import FrozenClockProvider
from configuration.models.services_config import (
    NotificationConfig,
    ServicesConfig,
)
from services.application import ExportApplicationService
from services.export import ExportFormat, ExportRequest
from services.identity import ServiceIdentityContext
from services.policies import SettingsAwarePolicyProvider
from services.results import ServiceSuccess

# ----------------------------------------------------------------- #
# Stubs
# ----------------------------------------------------------------- #


@dataclass
class _CaseRow:
    id: int
    scope: str
    status_id: int | None
    user_fields: dict[str, Any]
    version: int = 1
    deleted_at: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    notified_today: int = 0
    last_notification_date: datetime | None = None
    deadline: datetime | None = None


@dataclass
class _StatusRow:
    id: int
    scope: str
    name: str
    color: str | None = None
    sort_order: int = 0
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    deleted_at: datetime | None = None


class _CaseRepoForExport:
    def __init__(self, cases: list[_CaseRow]) -> None:
        self.cases = cases

    def insert(self, **kwargs: Any) -> int:
        return 0

    def update(self, *args: Any, **kwargs: Any) -> int:
        return 0

    def delete_soft(self, *args: Any, **kwargs: Any) -> Any:
        pass

    def restore(self, *args: Any, **kwargs: Any) -> bool:
        return False

    def get(self, case_id: int, *, scope: str) -> _CaseRow | None:
        return next(
            (c for c in self.cases if c.id == case_id and c.scope == scope),
            None,
        )

    def get_or_raise(self, case_id: int, *, scope: str) -> _CaseRow:
        row = self.get(case_id, scope=scope)
        if row is None:
            raise KeyError(case_id)
        return row

    def find(
        self,
        *,
        scope: str,
        status_id: int | None,
        include_deleted: bool,
    ) -> list[_CaseRow]:
        return [
            c
            for c in self.cases
            if c.scope == scope
            and (include_deleted or c.deleted_at is None)
            and (status_id is None or c.status_id == status_id)
        ]

    def mark_notified_batch(self, *args: Any, **kwargs: Any) -> int:
        return 0

    def batch_update(self, *args: Any, **kwargs: Any) -> int:
        return 0

    def purge_tombstones(self, *args: Any, **kwargs: Any) -> int:
        return 0


class _StatusRepoForExport:
    def __init__(self, statuses: list[_StatusRow]) -> None:
        self.statuses = statuses

    def add(self, *args: Any, **kwargs: Any) -> int:
        return 0

    def update(self, *args: Any, **kwargs: Any) -> bool:
        return True

    def delete(self, *args: Any, **kwargs: Any) -> bool:
        return True

    def get(self, status_id: int) -> _StatusRow | None:
        return next((s for s in self.statuses if s.id == status_id), None)

    def get_or_raise(self, status_id: int) -> _StatusRow:
        s = self.get(status_id)
        if s is None:
            raise KeyError(status_id)
        return s

    def find_all(
        self,
        *,
        scope: str,
        include_deleted: bool,
    ) -> list[_StatusRow]:
        return [
            s
            for s in self.statuses
            if s.scope == scope and (include_deleted or s.deleted_at is None)
        ]


class _NoopPublisher:
    def __init__(self) -> None:
        self.events: list = []

    def publish(self, name, payload, *, scope, correlation_id=None):
        self.events.append((name, dict(payload)))


class _StubConfigProvider:
    def __init__(self) -> None:
        from configuration.models.date_policy import DatePolicy

        self._services = ServicesConfig(
            notification_config=NotificationConfig(
                alert_threshold_days=30,
                danger_threshold_days=7,
            )
        )
        self._date = DatePolicy(format_priority=('DD/MM/YYYY',))

    def get_services_config(self):
        return self._services

    def get_date_policy(self):
        return self._date


# ----------------------------------------------------------------- #
# Fixtures
# ----------------------------------------------------------------- #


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


@pytest.fixture
def policy_provider() -> SettingsAwarePolicyProvider:
    return SettingsAwarePolicyProvider(config_provider=_StubConfigProvider())


@pytest.fixture
def sample_cases() -> list[_CaseRow]:
    return [
        _CaseRow(
            id=1,
            scope='workspace1',
            status_id=10,
            user_fields={'mark_name': 'Acme'},
            deadline=datetime(2026, 6, 15, tzinfo=UTC),  # 38 days out → SAFE.
        ),
        _CaseRow(
            id=2,
            scope='workspace1',
            status_id=11,
            user_fields={'mark_name': 'Beta'},
            deadline=datetime(2026, 5, 28, tzinfo=UTC),  # 20 days → WARNING.
        ),
        _CaseRow(
            id=3,
            scope='workspace1',
            status_id=10,
            user_fields={'mark_name': 'NoDeadline'},
            deadline=None,
        ),
    ]


@pytest.fixture
def sample_statuses() -> list[_StatusRow]:
    return [
        _StatusRow(id=10, scope='workspace1', name='Active'),
        _StatusRow(id=11, scope='workspace1', name='Pending'),
    ]


# ----------------------------------------------------------------- #
# ExportApplicationService — Excel
# ----------------------------------------------------------------- #


class TestExportExcel:
    def test_export_writes_excel_file(
        self,
        sample_cases,
        sample_statuses,
        policy_provider,
        clock,
        context,
        tmp_path,
    ) -> None:
        svc = ExportApplicationService(
            case_repository=_CaseRepoForExport(sample_cases),
            status_repository=_StatusRepoForExport(sample_statuses),
            policy_provider=policy_provider,
            clock=clock,
            event_publisher=_NoopPublisher(),
        )
        target = tmp_path / 'export.xlsx'
        result = svc.export(
            ExportRequest(
                format=ExportFormat.EXCEL,
                target_path=target,
            ),
            context,
        )
        assert isinstance(result, ServiceSuccess)
        assert result.value.row_count == 3
        assert target.exists()
        assert target.stat().st_size > 0

    def test_export_excel_publishes_events(
        self,
        sample_cases,
        sample_statuses,
        policy_provider,
        clock,
        context,
        tmp_path,
    ) -> None:
        publisher = _NoopPublisher()
        svc = ExportApplicationService(
            case_repository=_CaseRepoForExport(sample_cases),
            status_repository=_StatusRepoForExport(sample_statuses),
            policy_provider=policy_provider,
            clock=clock,
            event_publisher=publisher,
        )
        svc.export(
            ExportRequest(
                format=ExportFormat.EXCEL,
                target_path=tmp_path / 'export.xlsx',
            ),
            context,
        )
        names = [e[0] for e in publisher.events]
        assert 'export.started' in names
        assert 'export.completed' in names

    def test_export_excel_resolves_status_label(
        self,
        sample_cases,
        sample_statuses,
        policy_provider,
        clock,
        context,
        tmp_path,
    ) -> None:
        from openpyxl import load_workbook

        svc = ExportApplicationService(
            case_repository=_CaseRepoForExport(sample_cases),
            status_repository=_StatusRepoForExport(sample_statuses),
            policy_provider=policy_provider,
            clock=clock,
            event_publisher=_NoopPublisher(),
        )
        target = tmp_path / 'export.xlsx'
        svc.export(
            ExportRequest(format=ExportFormat.EXCEL, target_path=target),
            context,
        )
        wb = load_workbook(target)
        ws = wb.active
        # Header row + 3 data rows.
        assert ws.cell(row=1, column=1).value == 'case_id'
        assert ws.cell(row=1, column=4).value == 'status_label'
        # Find the Acme row.
        for r in range(2, 5):
            if ws.cell(row=r, column=2).value == 'Acme':
                assert ws.cell(row=r, column=4).value == 'Active'
                break
        else:
            pytest.fail('Acme row not found in export')


# ----------------------------------------------------------------- #
# ExportApplicationService — iCal
# ----------------------------------------------------------------- #


class TestExportICal:
    def test_export_writes_ical_file(
        self,
        sample_cases,
        sample_statuses,
        policy_provider,
        clock,
        context,
        tmp_path,
    ) -> None:
        svc = ExportApplicationService(
            case_repository=_CaseRepoForExport(sample_cases),
            status_repository=_StatusRepoForExport(sample_statuses),
            policy_provider=policy_provider,
            clock=clock,
            event_publisher=_NoopPublisher(),
        )
        target = tmp_path / 'export.ics'
        result = svc.export(
            ExportRequest(format=ExportFormat.ICAL, target_path=target),
            context,
        )
        assert isinstance(result, ServiceSuccess)
        assert target.exists()
        content = target.read_text(encoding='utf-8')
        assert 'BEGIN:VCALENDAR' in content
        assert 'END:VCALENDAR' in content

    def test_ical_skips_cases_without_deadline(
        self,
        sample_cases,
        sample_statuses,
        policy_provider,
        clock,
        context,
        tmp_path,
    ) -> None:
        svc = ExportApplicationService(
            case_repository=_CaseRepoForExport(sample_cases),
            status_repository=_StatusRepoForExport(sample_statuses),
            policy_provider=policy_provider,
            clock=clock,
            event_publisher=_NoopPublisher(),
        )
        target = tmp_path / 'export.ics'
        svc.export(
            ExportRequest(format=ExportFormat.ICAL, target_path=target),
            context,
        )
        content = target.read_text(encoding='utf-8')
        # 2 of the 3 cases have a deadline.
        vevent_count = content.count('BEGIN:VEVENT')
        assert vevent_count == 2

    def test_ical_includes_summary_with_deadline_status(
        self,
        sample_cases,
        sample_statuses,
        policy_provider,
        clock,
        context,
        tmp_path,
    ) -> None:
        svc = ExportApplicationService(
            case_repository=_CaseRepoForExport(sample_cases),
            status_repository=_StatusRepoForExport(sample_statuses),
            policy_provider=policy_provider,
            clock=clock,
            event_publisher=_NoopPublisher(),
        )
        target = tmp_path / 'export.ics'
        svc.export(
            ExportRequest(format=ExportFormat.ICAL, target_path=target),
            context,
        )
        content = target.read_text(encoding='utf-8')
        assert 'Acme' in content
        assert 'Beta' in content
