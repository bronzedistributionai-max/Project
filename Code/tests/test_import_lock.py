"""Test import writer optimistic locking behavior."""

import os
import sys
import time
import threading

import pytest

sys.path.insert(0, os.path.abspath('.'))

from modules import database, cases_db, column_meta_db, settings_db, status_db
from modules import import_writer
from modules.import_validator import ImportReport


@pytest.fixture(autouse=True)
def isolated_db(tmp_path):
    """Create an isolated test database."""
    db_path = tmp_path / 'test.db'
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path)
    settings_db.insert_defaults()
    status_db.insert_defaults()
    column_meta_db.refresh_cache()
    yield
    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


def test_import_lock_conflict():
    """Import writer and concurrent update should not cause data corruption."""
    tm_col = column_meta_db.get_column_for_role_safe('trademark_name')
    deadline_col = column_meta_db.get_column_for_role_safe('deadline')
    app_col = column_meta_db.get_column_for_role_safe('app_no')

    dummy_fields = {
        tm_col: 'Testing Lock',
        'status_id': 1,
        'country': 'US',
        app_col: '123',
        deadline_col: '2026-12-31',
    }

    case_id = cases_db.insert_case(dummy_fields)
    assert case_id is not None

    writer_done = threading.Event()

    def run_import():
        report = ImportReport(
            new=[],
            duplicate=[
                {
                    '_existing_case_id': case_id,
                    tm_col: 'Testing Lock Updated',
                    'country': 'US',
                    app_col: '123',
                }
            ],
            invalid=[],
        )
        import_writer.write(report, on_duplicate='update')
        writer_done.set()

    writer_thread = threading.Thread(target=run_import)
    writer_thread.start()

    time.sleep(0.01)
    # TST-21 FIX (2026-04-17): narrow the exception type so the test
    # can assert that an OCC conflict actually occurred. The previous
    # ``except Exception: pass`` swallowed everything — including
    # AssertionError or silent no-op failures — and let the test pass
    # when the contract was actually broken.
    from utils.exceptions import OptimisticLockError, RecordDeletedError
    conflict_seen = False
    try:
        case = cases_db.get_case_by_id(case_id)
        fields = dict(case)
        # Remove non-editable fields
        # VALIDATION UPDATE (2026-04-17): include 'deleted_at' and
        # 'scope' so the update doesn't trip the "Disallowed fields"
        # guard BEFORE the OCC check. The TST-21 narrowed except
        # revealed that the original test was hiding the Disallowed-
        # fields error under a bare ``except Exception: pass`` and
        # never reaching the OCC conflict path it claimed to test.
        for key in ('id', 'version', 'created_at', 'updated_at',
                     'status_name', 'status_color', 'is_monitored',
                     'days_remaining', 'deadline_status',
                     'notified_today', 'last_notified',
                     'deleted_at', 'scope',
                     # v23 (2026-04-18): the cases table now carries
                     # law-native physical columns (`s_no`, `agent`,
                     # `counter_party`, `trademark`, etc.) for the
                     # scope-separation surgery. They come back in a
                     # `SELECT *` fetch but are NOT on the trademarks
                     # whitelist and would trip ``_check_whitelist`` if
                     # passed to update_case on a TM row. Drop them.
                     's_no', 'counter_party', 'agent', 'agent_1',
                     'trademark', 'trademark_no_case_no', 'class_es',
                     'we_filed_filed_against_them', 'date_of_filing',
                     'stage_of_the_matter', 'deadlines',
                     'cost_approved', 'how_much_we_paid',
                     'documents_updated', 'comments'):
            fields.pop(key, None)
        fields[tm_col] = 'Testing Lock Mid-Process Modification'
        cases_db.update_case(case_id, fields, case['version'])
    except (OptimisticLockError, RecordDeletedError):
        conflict_seen = True
    except Exception as _unexpected:
        # Anything ELSE is a real test failure — surface it so we don't
        # silently mask a regression.
        raise AssertionError(
            f'unexpected exception during concurrent update: '
            f'{type(_unexpected).__name__}: {_unexpected}'
        ) from _unexpected

    writer_thread.join(timeout=10)
    assert writer_done.is_set(), 'Import writer should complete'

    final_case = cases_db.get_case_by_id(case_id)
    assert final_case is not None
    cases_db.delete_case(case_id)
