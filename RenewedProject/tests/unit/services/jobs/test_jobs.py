"""Tests for Sub-phase 6c jobs (Steps 12-14).

Per Phase 6 ``02_decisions_log.md`` D-02 + D-03 (APScheduler isolation) + D-06.
"""

from __future__ import annotations

import pytest

from services.jobs import (
    InMemorySchedulerAdapter,
    JobDescriptor,
    JobExecution,
    JobRegistrationError,
    JobRegistry,
    JobTrigger,
    SchedulerPort,
)

# ----------------------------------------------------------------- #
# JobRegistry (Step 12)
# ----------------------------------------------------------------- #


class TestJobRegistry:
    def test_register_and_get(self) -> None:
        registry = JobRegistry()
        descriptor = JobDescriptor(
            job_id='backup',
            callable_=lambda: None,
            trigger=JobTrigger.CRON,
            trigger_args={'hour': 2, 'minute': 0},
        )
        registry.register(descriptor)
        assert registry.get('backup') is descriptor
        assert 'backup' in registry
        assert len(registry) == 1

    def test_duplicate_registration_raises(self) -> None:
        registry = JobRegistry()
        descriptor = JobDescriptor(
            job_id='backup',
            callable_=lambda: None,
            trigger=JobTrigger.INTERVAL,
            trigger_args={'seconds': 60},
        )
        registry.register(descriptor)
        with pytest.raises(JobRegistrationError):
            registry.register(descriptor)

    def test_all_descriptors_sorted(self) -> None:
        registry = JobRegistry()
        for jid in ('zeta', 'alpha', 'middle'):
            registry.register(
                JobDescriptor(
                    job_id=jid,
                    callable_=lambda: None,
                    trigger=JobTrigger.INTERVAL,
                    trigger_args={'seconds': 1},
                )
            )
        ids = [d.job_id for d in registry.all_descriptors()]
        assert ids == ['alpha', 'middle', 'zeta']

    def test_get_missing_returns_none(self) -> None:
        registry = JobRegistry()
        assert registry.get('missing') is None
        assert 'missing' not in registry


# ----------------------------------------------------------------- #
# InMemorySchedulerAdapter (Step 13)
# ----------------------------------------------------------------- #


class TestInMemorySchedulerAdapter:
    def test_satisfies_scheduler_port_protocol(self) -> None:
        adapter = InMemorySchedulerAdapter()
        assert isinstance(adapter, SchedulerPort)

    def test_schedule_all_registers_descriptors(self) -> None:
        registry = JobRegistry()
        registry.register(
            JobDescriptor(
                job_id='job1',
                callable_=lambda: None,
                trigger=JobTrigger.INTERVAL,
                trigger_args={'seconds': 30},
            )
        )
        adapter = InMemorySchedulerAdapter()
        adapter.schedule_all(registry)
        pending = adapter.list_pending()
        assert len(pending) == 1
        assert pending[0].job_id == 'job1'

    def test_trigger_now_executes_callable(self) -> None:
        fired: list[str] = []
        registry = JobRegistry()
        registry.register(
            JobDescriptor(
                job_id='job1',
                callable_=lambda: fired.append('A'),
                trigger=JobTrigger.INTERVAL,
                trigger_args={'seconds': 30},
            )
        )
        adapter = InMemorySchedulerAdapter()
        adapter.schedule_all(registry)
        assert adapter.trigger_now('job1') is True
        assert fired == ['A']
        assert adapter.fire_count('job1') == 1

    def test_trigger_now_missing_returns_false(self) -> None:
        adapter = InMemorySchedulerAdapter()
        assert adapter.trigger_now('missing') is False

    def test_shutdown_blocks_new_submissions(self) -> None:
        registry = JobRegistry()
        registry.register(
            JobDescriptor(
                job_id='job1',
                callable_=lambda: None,
                trigger=JobTrigger.INTERVAL,
                trigger_args={'seconds': 30},
            )
        )
        adapter = InMemorySchedulerAdapter()
        adapter.schedule_all(registry)
        adapter.shutdown(timeout_seconds=1.0)
        # Cannot trigger after shutdown.
        assert adapter.trigger_now('job1') is False

    def test_list_pending_returns_job_executions(self) -> None:
        registry = JobRegistry()
        registry.register(
            JobDescriptor(
                job_id='job1',
                callable_=lambda: None,
                trigger=JobTrigger.INTERVAL,
                trigger_args={'seconds': 30},
            )
        )
        adapter = InMemorySchedulerAdapter()
        adapter.schedule_all(registry)
        pending = adapter.list_pending()
        assert len(pending) == 1
        assert isinstance(pending[0], JobExecution)
        assert pending[0].pending is True


# ----------------------------------------------------------------- #
# APScheduler isolation invariant (Phase 6 D-03)
# ----------------------------------------------------------------- #


class TestAPSchedulerIsolation:
    def test_only_one_file_imports_apscheduler(self) -> None:
        """Per Phase 6 D-03: only ``scheduler_adapter_apscheduler.py``
        may have ``from apscheduler`` imports.
        """
        import re
        from pathlib import Path

        services_dir = Path(__file__).resolve().parents[4] / 'src' / 'services'
        violations: list[str] = []
        for py_file in services_dir.rglob('*.py'):
            if py_file.name == 'scheduler_adapter_apscheduler.py':
                continue
            text = py_file.read_text(encoding='utf-8')
            # Match real import statements only (line start, possibly indented).
            if re.search(r'^[ \t]*from apscheduler[\s\.]', text, flags=re.MULTILINE):
                violations.append(str(py_file))
        assert violations == [], (
            f'Phase 6 D-03 violation: `from apscheduler` outside the adapter file: {violations}'
        )

    def test_apscheduler_adapter_constructible_and_satisfies_port(self) -> None:
        from services.jobs.scheduler_adapter_apscheduler import APSchedulerAdapter

        adapter = APSchedulerAdapter()
        assert isinstance(adapter, SchedulerPort)
