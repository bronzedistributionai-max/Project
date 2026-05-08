"""Tests for Sub-phase 6b application services (Steps 6-11).

Per Phase 6 ``02_decisions_log.md`` D-02 + D-06.

Covers:

- CaseApplicationService (Step 6) — create / update / soft_delete / restore.
- CaseQueryService (Step 7) — list_cases / get_case_detail.
- ImportApplicationService (Step 8) — execute_plan with cancellation + DL.
- NotificationCycleService (Step 11) — run_cycle with dispatch + dedup.

Uses in-process stubs for Phase 4 repositories + Phase 1 events / reliability.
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
from services.application import (
    CaseApplicationService,
    CaseFilter,
    CaseQueryService,
    CreateCaseInput,
    ImportApplicationService,
    NotificationCycleService,
    UpdateCaseInput,
)
from services.dead_letter import (
    DeadLetterDispositionAction,
    DeadLetterService,
)
from services.identity import ServiceIdentityContext
from services.import_pipeline import ImportPlan, ParsedRow
from services.notifications import (
    DispatchResult,
    NotificationRequest,
    ToastRequest,
)
from services.policies import SettingsAwarePolicyProvider
from services.results import ServiceFailure, ServiceSuccess

# ----------------------------------------------------------------- #
# Stub fixtures
# ----------------------------------------------------------------- #


@dataclass
class _CaseRow:
    """Minimal CaseDTO-shaped stub."""

    id: int
    scope: str
    status_id: int | None
    user_fields: dict[str, Any]
    version: int
    deleted_at: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    notified_today: int = 0
    last_notification_date: datetime | None = None
    deadline: datetime | None = None


class _StubCaseRepo:
    """Tiny in-memory case repo for tests.

    Phase 4's real impl is more complex; this only honors the methods
    the services call.
    """

    def __init__(self) -> None:
        self.rows: dict[int, _CaseRow] = {}
        self._next_id = 1

    def insert(
        self,
        *,
        scope: str,
        status_id: int | None,
        user_fields: dict[str, Any],
        deadline: datetime | None,
        audit_ctx: object,
    ) -> int:
        cid = self._next_id
        self._next_id += 1
        self.rows[cid] = _CaseRow(
            id=cid,
            scope=scope,
            status_id=status_id,
            user_fields=dict(user_fields),
            version=1,
            deadline=deadline,
        )
        return cid

    def update(
        self,
        case_id: int,
        *,
        expected_version: int,
        fields: dict[str, Any],
        audit_ctx: object,
    ) -> int:
        row = self.rows[case_id]
        if row.version != expected_version:
            raise RuntimeError('version conflict')
        row.user_fields.update(fields)
        row.version += 1
        return row.version

    def delete_soft(
        self,
        case_id: int,
        *,
        expected_version: int,
        audit_ctx: object,
    ) -> datetime:
        row = self.rows[case_id]
        if row.version != expected_version:
            raise RuntimeError('version conflict')
        ts = datetime.now(UTC)
        row.deleted_at = ts
        return ts

    def restore(self, case_id: int, *, audit_ctx: object) -> bool:
        row = self.rows.get(case_id)
        if row is None or row.deleted_at is None:
            return False
        row.deleted_at = None
        return True

    def get(self, case_id: int, *, scope: str) -> _CaseRow | None:
        row = self.rows.get(case_id)
        if row is None or row.scope != scope or row.deleted_at is not None:
            return None
        return row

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
            r
            for r in self.rows.values()
            if r.scope == scope
            and (include_deleted or r.deleted_at is None)
            and (status_id is None or r.status_id == status_id)
        ]

    def mark_notified_batch(
        self,
        case_ids: tuple[int, ...],
        *,
        scope: str,
        audit_ctx: object,
    ) -> int:
        count = 0
        for cid in case_ids:
            row = self.rows.get(cid)
            if row is not None and row.scope == scope:
                row.notified_today = 1
                count += 1
        return count

    def batch_update(
        self,
        case_ids: tuple[int, ...],
        *,
        fields: dict[str, Any],
        audit_ctx: object,
    ) -> int:
        return 0

    def purge_tombstones(
        self,
        retention_days: int,
        *,
        scope: str | None,
    ) -> int:
        return 0


class _StubDLRepo:
    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []
        self._next = 1

    def insert(
        self,
        *,
        scope: str,
        request_kind: str,
        payload: dict[str, Any],
        failure_reason: str,
        attempts: int,
        audit_ctx: object,
    ) -> int:
        i = self._next
        self._next += 1
        self.entries.append(
            {
                'dl_id': i,
                'scope': scope,
                'request_kind': request_kind,
                'payload': payload,
                'failure_reason': failure_reason,
                'attempts': attempts,
                'status': 'pending',
            }
        )
        return i

    def get(self, dl_id: int) -> dict[str, Any] | None:
        for e in self.entries:
            if e['dl_id'] == dl_id:
                return e
        return None

    def list_pending(self, *, scope: str, max_rows: int) -> list[dict[str, Any]]:
        return [e for e in self.entries if e['scope'] == scope][:max_rows]

    def update_disposition(
        self,
        dl_id: int,
        *,
        disposition: str,
        action: str,
        audit_ctx: object,
    ) -> bool:
        for e in self.entries:
            if e['dl_id'] == dl_id:
                e['status'] = disposition
                e['disposition_action'] = action
                return True
        return False


class _NoopFileSafety:
    def ensure_inside(self, path, root):
        pass

    def is_safe_path(self, path, root):
        return True

    def atomic_write(self, path, content):
        path.write_bytes(content)

    def safe_remove(self, path):
        if path.exists():
            path.unlink()

    def safe_rename(self, src, dst):
        src.replace(dst)


class _NoopRetryExecutor:
    def run(self, operation, *, classify=None, breaker=None):
        return operation()


class _CollectingPublisher:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict, str, str | None]] = []

    def publish(self, name, payload, *, scope, correlation_id=None):
        self.events.append((name, dict(payload), scope, correlation_id))


class _NoopAudit:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def write_event(self, **kwargs):
        self.calls.append(kwargs)


class _CollectingDispatcher:
    def __init__(self) -> None:
        self.requests: list[NotificationRequest] = []

    def dispatch(self, request: NotificationRequest) -> DispatchResult:
        self.requests.append(request)
        return DispatchResult(request_id=request.request_id, delivered=True)

    def dispatch_toast(self, request: ToastRequest) -> DispatchResult:
        return DispatchResult(request_id='toast', delivered=True)


class _StubConfigProvider:
    def __init__(self, services_config=None, date_policy=None) -> None:
        from configuration.models.date_policy import DatePolicy

        self._services = services_config or ServicesConfig(
            notification_config=NotificationConfig(
                alert_threshold_days=30,
                danger_threshold_days=7,
                notify_expired=True,
                repeat_notifications=False,
            )
        )
        self._date = date_policy or DatePolicy(format_priority=('DD/MM/YYYY',))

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
def case_repo() -> _StubCaseRepo:
    return _StubCaseRepo()


@pytest.fixture
def policy_provider() -> SettingsAwarePolicyProvider:
    return SettingsAwarePolicyProvider(config_provider=_StubConfigProvider())


@pytest.fixture
def clock_today_2026() -> FrozenClockProvider:
    from datetime import date

    return FrozenClockProvider(anchor_date=date(2026, 5, 8))


# ----------------------------------------------------------------- #
# CaseApplicationService (Step 6)
# ----------------------------------------------------------------- #


class TestCaseApplicationService:
    def _make_service(
        self,
        case_repo: _StubCaseRepo,
        clock: FrozenClockProvider,
        policy_provider: SettingsAwarePolicyProvider,
        tmp_path,
    ):
        from services.files import FileService, FileServiceConfig

        files_root = tmp_path / 'files'
        files_root.mkdir()
        file_service = FileService(
            file_safety=_NoopFileSafety(),
            retry_executor=_NoopRetryExecutor(),
            clock=clock,
            config=FileServiceConfig(files_root=files_root),
        )
        return CaseApplicationService(
            case_repository=case_repo,
            file_service=file_service,
            policy_provider=policy_provider,
            clock=clock,
            event_publisher=_CollectingPublisher(),
            audit_port=_NoopAudit(),
        )

    def test_create_case_inserts_row(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
        tmp_path,
    ):
        svc = self._make_service(case_repo, clock_today_2026, policy_provider, tmp_path)
        result = svc.create_case(
            CreateCaseInput(fields={'mark_name': 'Acme', 'mark_no': '12345'}),
            context,
        )
        assert isinstance(result, ServiceSuccess)
        assert result.value.case_id in case_repo.rows
        assert case_repo.rows[result.value.case_id].user_fields['mark_name'] == 'Acme'

    def test_create_case_publishes_event(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
        tmp_path,
    ):
        from services.files import FileService, FileServiceConfig

        files_root = tmp_path / 'files'
        files_root.mkdir()
        publisher = _CollectingPublisher()
        svc = CaseApplicationService(
            case_repository=case_repo,
            file_service=FileService(
                file_safety=_NoopFileSafety(),
                retry_executor=_NoopRetryExecutor(),
                clock=clock_today_2026,
                config=FileServiceConfig(files_root=files_root),
            ),
            policy_provider=policy_provider,
            clock=clock_today_2026,
            event_publisher=publisher,
            audit_port=_NoopAudit(),
        )
        svc.create_case(
            CreateCaseInput(fields={'mark_name': 'Acme'}),
            context,
        )
        names = [e[0] for e in publisher.events]
        assert 'cases.added' in names

    def test_update_case_increments_version(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
        tmp_path,
    ):
        svc = self._make_service(case_repo, clock_today_2026, policy_provider, tmp_path)
        create = svc.create_case(
            CreateCaseInput(fields={'mark_name': 'Acme'}),
            context,
        )
        case_id = create.value.case_id
        update = svc.update_case(
            UpdateCaseInput(
                case_id=case_id,
                original_version=1,
                fields={'mark_name': 'Acme Renamed'},
            ),
            context,
        )
        assert isinstance(update, ServiceSuccess)
        assert update.value.version == 2

    def test_update_case_version_conflict_returns_failure(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
        tmp_path,
    ):
        svc = self._make_service(case_repo, clock_today_2026, policy_provider, tmp_path)
        create = svc.create_case(
            CreateCaseInput(fields={'mark_name': 'Acme'}),
            context,
        )
        case_id = create.value.case_id
        result = svc.update_case(
            UpdateCaseInput(
                case_id=case_id,
                original_version=99,  # WRONG
                fields={'mark_name': 'X'},
            ),
            context,
        )
        assert isinstance(result, ServiceFailure)

    def test_soft_delete_then_restore(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
        tmp_path,
    ):
        svc = self._make_service(case_repo, clock_today_2026, policy_provider, tmp_path)
        create = svc.create_case(
            CreateCaseInput(fields={'mark_name': 'Acme'}),
            context,
        )
        case_id = create.value.case_id
        delete = svc.soft_delete_case(case_id, original_version=1, context=context)
        assert isinstance(delete, ServiceSuccess)
        assert case_repo.rows[case_id].deleted_at is not None
        restore = svc.restore_case(case_id, context)
        assert isinstance(restore, ServiceSuccess)
        assert restore.value.restored is True
        assert case_repo.rows[case_id].deleted_at is None


# ----------------------------------------------------------------- #
# CaseQueryService (Step 7)
# ----------------------------------------------------------------- #


class TestCaseQueryService:
    def test_list_cases_returns_enriched_dtos(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
    ):
        # Pre-populate via repo directly.
        case_repo.insert(
            scope='workspace1',
            status_id=None,
            user_fields={'mark_name': 'Acme'},
            deadline=datetime(2026, 6, 1, tzinfo=UTC),
            audit_ctx=object(),
        )
        case_repo.insert(
            scope='workspace1',
            status_id=None,
            user_fields={'mark_name': 'Other'},
            deadline=None,
            audit_ctx=object(),
        )
        svc = CaseQueryService(
            case_repository=case_repo,
            policy_provider=policy_provider,
            clock=clock_today_2026,
        )
        result = svc.list_cases(CaseFilter(), context)
        assert isinstance(result, ServiceSuccess)
        assert result.value.total_count == 2
        # Case 1 has a deadline → should have a deadline_status.
        case1 = next(c for c in result.value.cases if c.user_fields['mark_name'] == 'Acme')
        assert case1.deadline_status != ''
        assert case1.days_remaining is not None
        # Case 2 has no deadline → empty deadline_status.
        case2 = next(c for c in result.value.cases if c.user_fields['mark_name'] == 'Other')
        assert case2.deadline_status == ''

    def test_get_case_detail_missing_returns_none(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
    ):
        svc = CaseQueryService(
            case_repository=case_repo,
            policy_provider=policy_provider,
            clock=clock_today_2026,
        )
        result = svc.get_case_detail(case_id=99, context=context)
        assert isinstance(result, ServiceSuccess)
        assert result.value is None


# ----------------------------------------------------------------- #
# ImportApplicationService (Step 8)
# ----------------------------------------------------------------- #


class TestImportApplicationService:
    def test_execute_plan_persists_rows(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
        tmp_path,
    ):
        publisher = _CollectingPublisher()
        dl_service = DeadLetterService(
            repository=_StubDLRepo(),
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        svc = ImportApplicationService(
            case_repository=case_repo,
            policy_provider=policy_provider,
            dead_letter_service=dl_service,
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        plan = ImportPlan(
            source_file=tmp_path / 'cases.xlsx',
            sheet_name='Sheet1',
            total_rows=2,
        )
        rows = (
            ParsedRow(
                row_index=1,
                parsed_values={'mark_name': 'Row1'},
            ),
            ParsedRow(
                row_index=2,
                parsed_values={'mark_name': 'Row2'},
            ),
        )
        result = svc.execute_plan(plan, rows, context)
        assert isinstance(result, ServiceSuccess)
        assert result.value.rows_committed == 2
        assert len(case_repo.rows) == 2

    def test_execute_plan_skips_rows_with_parse_errors(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
        tmp_path,
    ):
        publisher = _CollectingPublisher()
        dl_service = DeadLetterService(
            repository=_StubDLRepo(),
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        svc = ImportApplicationService(
            case_repository=case_repo,
            policy_provider=policy_provider,
            dead_letter_service=dl_service,
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        plan = ImportPlan(
            source_file=tmp_path / 'cases.xlsx',
            sheet_name='Sheet1',
            total_rows=1,
        )
        rows = (
            ParsedRow(
                row_index=1,
                parsed_values={},
                parse_errors=(('deadline', 'unparseable date'),),
            ),
        )
        result = svc.execute_plan(plan, rows, context)
        assert isinstance(result, ServiceSuccess)
        assert result.value.rows_skipped == 1
        assert result.value.rows_committed == 0


# ----------------------------------------------------------------- #
# NotificationCycleService (Step 11)
# ----------------------------------------------------------------- #


class TestNotificationCycleService:
    def test_run_cycle_dispatches_for_warning_cases(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
    ):
        # 30 days alert threshold + today=2026-05-08 → deadline 2026-05-15 (7 days
        # ≤ danger 7). Wait, that's danger. Let's pick a deadline 20 days out for warning.
        case_repo.insert(
            scope='workspace1',
            status_id=None,
            user_fields={'mark_name': 'Warn'},
            deadline=datetime(2026, 5, 28, tzinfo=UTC),  # 20 days out → WARNING
            audit_ctx=object(),
        )
        dispatcher = _CollectingDispatcher()
        publisher = _CollectingPublisher()
        dl_service = DeadLetterService(
            repository=_StubDLRepo(),
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        svc = NotificationCycleService(
            case_repository=case_repo,
            policy_provider=policy_provider,
            dispatcher=dispatcher,
            dead_letter_service=dl_service,
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        result = svc.run_cycle(context)
        assert isinstance(result, ServiceSuccess)
        assert result.value.cases_dispatched == 1
        assert len(dispatcher.requests) == 1

    def test_run_cycle_dedups_within_same_cycle(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
    ):
        case_repo.insert(
            scope='workspace1',
            status_id=None,
            user_fields={'mark_name': 'Once'},
            deadline=datetime(2026, 5, 28, tzinfo=UTC),
            audit_ctx=object(),
        )
        # The cycle is one-shot per call. Within this single call, the case is
        # dispatched once. The same case should NOT be dispatched twice within
        # the same cycle (would only happen if find() returned duplicates).
        dispatcher = _CollectingDispatcher()
        publisher = _CollectingPublisher()
        dl_service = DeadLetterService(
            repository=_StubDLRepo(),
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        svc = NotificationCycleService(
            case_repository=case_repo,
            policy_provider=policy_provider,
            dispatcher=dispatcher,
            dead_letter_service=dl_service,
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        result = svc.run_cycle(context)
        assert result.value.cases_dispatched == 1

    def test_run_cycle_skips_already_notified_today(
        self,
        case_repo,
        clock_today_2026,
        policy_provider,
        context,
    ):
        case_repo.insert(
            scope='workspace1',
            status_id=None,
            user_fields={'mark_name': 'AlreadyNotified'},
            deadline=datetime(2026, 5, 28, tzinfo=UTC),
            audit_ctx=object(),
        )
        # Mark notified.
        for r in case_repo.rows.values():
            r.notified_today = 1
        dispatcher = _CollectingDispatcher()
        publisher = _CollectingPublisher()
        dl_service = DeadLetterService(
            repository=_StubDLRepo(),
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        svc = NotificationCycleService(
            case_repository=case_repo,
            policy_provider=policy_provider,
            dispatcher=dispatcher,
            dead_letter_service=dl_service,
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        result = svc.run_cycle(context)
        # WARNING case already notified_today → should be suppressed.
        assert result.value.cases_dispatched == 0
        assert result.value.cases_suppressed == 1


# ----------------------------------------------------------------- #
# DeadLetterService (Step 10)
# ----------------------------------------------------------------- #


class TestDeadLetterService:
    def test_add_entry_persists_and_publishes(
        self,
        clock_today_2026,
        context,
    ):
        repo = _StubDLRepo()
        publisher = _CollectingPublisher()
        svc = DeadLetterService(
            repository=repo,
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        result = svc.add_entry(
            request_kind='import.row',
            payload={'row_index': 3, 'data': 'something'},
            failure_reason='IMPORT_PARSE_FAILED',
            attempts=1,
            context=context,
        )
        assert isinstance(result, ServiceSuccess)
        assert len(repo.entries) == 1
        names = [e[0] for e in publisher.events]
        assert 'dead_letter.added' in names

    def test_list_pending_returns_entries(
        self,
        clock_today_2026,
        context,
    ):
        repo = _StubDLRepo()
        publisher = _CollectingPublisher()
        svc = DeadLetterService(
            repository=repo,
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        svc.add_entry(
            request_kind='x',
            payload={},
            failure_reason='r',
            attempts=1,
            context=context,
        )
        result = svc.list_pending(context)
        assert isinstance(result, ServiceSuccess)
        assert len(result.value) == 1

    def test_apply_disposition_requeue(
        self,
        clock_today_2026,
        context,
    ):
        repo = _StubDLRepo()
        publisher = _CollectingPublisher()
        svc = DeadLetterService(
            repository=repo,
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        add_result = svc.add_entry(
            request_kind='x',
            payload={},
            failure_reason='r',
            attempts=1,
            context=context,
        )
        dl_id = add_result.value
        result = svc.apply_disposition(dl_id, DeadLetterDispositionAction.REQUEUE, context)
        assert isinstance(result, ServiceSuccess)
        # Status should be 'requeued'.
        entry = repo.get(dl_id)
        assert entry is not None
        assert entry['status'] == 'requeued'

    def test_apply_disposition_discard(
        self,
        clock_today_2026,
        context,
    ):
        repo = _StubDLRepo()
        publisher = _CollectingPublisher()
        svc = DeadLetterService(
            repository=repo,
            clock=clock_today_2026,
            event_publisher=publisher,
        )
        add_result = svc.add_entry(
            request_kind='x',
            payload={},
            failure_reason='r',
            attempts=1,
            context=context,
        )
        dl_id = add_result.value
        svc.apply_disposition(dl_id, DeadLetterDispositionAction.DISCARD, context)
        entry = repo.get(dl_id)
        assert entry is not None
        assert entry['status'] == 'disposed'
