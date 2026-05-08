"""Test RecordForm N/A deadline toggle — PyQt6 version.

Verifies that checking the 'exp_date_is_na' checkbox disables and clears
the exp_date field, and unchecking it re-enables it.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath('.'))

from PyQt6.QtWidgets import QApplication, QLineEdit

from modules import database, status_db, column_meta_db
from ui.redesign.record_form import RecordForm

# Ensure a QApplication exists (singleton)
app = QApplication.instance() or QApplication(sys.argv)


@pytest.fixture(autouse=True)
def isolated_db(tmp_path):
    """Create an isolated test database."""
    db_path = tmp_path / 'test.db'
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path)
    status_db.insert_defaults()
    column_meta_db.refresh_cache()
    yield
    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


class TestNADeadlineToggle:
    """RecordForm: toggling exp_date_is_na disables/enables exp_date."""

    def _make_form(self) -> RecordForm:
        form = RecordForm(case=None)
        return form

    def test_na_checkbox_exists(self):
        form = self._make_form()
        assert form._na_cb is not None, 'N/A checkbox should be created'
        form.close()

    def test_checking_na_disables_exp_date(self):
        form = self._make_form()
        deadline_col = column_meta_db.get_column_for_role_safe('deadline')
        exp_date = form._entries.get(deadline_col)
        assert isinstance(exp_date, QLineEdit), f'Expected QLineEdit for {deadline_col}, got {type(exp_date)}'

        # Set a date first
        exp_date.setText('2026-12-31')
        assert exp_date.isEnabled()

        # Check N/A
        form._na_cb.setChecked(True)
        assert not exp_date.isEnabled(), 'exp_date should be disabled when N/A is checked'
        assert exp_date.text() == '', 'exp_date should be cleared when N/A is checked'
        form.close()

    def test_unchecking_na_enables_exp_date(self):
        form = self._make_form()
        deadline_col = column_meta_db.get_column_for_role_safe('deadline')
        exp_date = form._entries.get(deadline_col)

        # Check then uncheck
        form._na_cb.setChecked(True)
        form._na_cb.setChecked(False)
        assert exp_date.isEnabled(), 'exp_date should be re-enabled when N/A is unchecked'
        form.close()
