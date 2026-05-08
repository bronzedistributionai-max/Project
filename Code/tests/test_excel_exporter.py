"""Tests for modules.excel_exporter — export cases to Excel.

Verifies round-trip compatibility: exported file can be read back with pandas.
"""

import pytest
import pandas as pd

from modules import database, cases_db
from modules.excel_exporter import export_cases


@pytest.fixture
def tmp_db(tmp_path):
    """Create an isolated test database with sample cases."""
    db_path = tmp_path / 'test.db'

    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None

    database.initialize(db_path)

    # Insert sample cases. Post-v24 (2026-04-23 Option A): only the
    # canonical 5 fields + exp_date_is_na are valid. Removed legacy
    # ``transaction_type`` and ``classes``.
    cases_db.insert_case({
        'mark_text': 'BrandAlpha',
        'app_no': 'TM-001',
        'country': 'UAE',
        'logo': 'logo-alpha.png',
        'exp_date': '2026-06-15',
        'exp_date_is_na': 0,
    })
    cases_db.insert_case({
        'mark_text': 'BrandBeta',
        'app_no': 'TM-002',
        'country': 'Jordan',
        'exp_date_is_na': 1,
    })

    yield tmp_path

    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


class TestExportCases:
    def test_export_creates_file(self, tmp_db):
        out = tmp_db / 'export.xlsx'
        count = export_cases(out)
        assert count == 2
        assert out.exists()

    def test_export_readable_by_pandas(self, tmp_db):
        out = tmp_db / 'export.xlsx'
        export_cases(out)

        df = pd.read_excel(out, engine='openpyxl')
        assert len(df) == 2
        assert 'Mark text' in df.columns
        assert 'COUNTRIES OF REGISTRARY' in df.columns
        assert 'Exp. date' in df.columns
        assert 'Status' in df.columns

    def test_export_contains_correct_data(self, tmp_db):
        out = tmp_db / 'export.xlsx'
        export_cases(out)

        df = pd.read_excel(out, engine='openpyxl')
        marks = df['Mark text'].tolist()
        assert 'BrandAlpha' in marks
        assert 'BrandBeta' in marks

    def test_export_deadline_na_readable(self, tmp_db):
        out = tmp_db / 'export.xlsx'
        export_cases(out)

        df = pd.read_excel(out, engine='openpyxl')
        # BrandBeta has exp_date_is_na=1 → 'Yes'
        beta_row = df[df['Mark text'] == 'BrandBeta'].iloc[0]
        assert beta_row['Exp. Date N/A'] == 'Yes'

    def test_export_logo_field_present(self, tmp_db):
        """A non-essential canonical field (logo) survives the export
        round-trip. Post-v24 replacement for the pre-v24 ``classes``
        export test — logo is the only non-role canonical column."""
        out = tmp_db / 'export.xlsx'
        export_cases(out)

        df = pd.read_excel(out, engine='openpyxl')
        alpha_row = df[df['Mark text'] == 'BrandAlpha'].iloc[0]
        assert alpha_row['Logo'] == 'logo-alpha.png'

    def test_export_empty_db_raises(self, tmp_db):
        """Exporting from empty DB should raise ValueError."""
        # Delete all cases
        conn = database.get_connection()
        conn.execute('DELETE FROM cases')
        conn.commit()

        out = tmp_db / 'export.xlsx'
        with pytest.raises(ValueError, match='empty'):
            export_cases(out)

    def test_export_formula_injection_sanitized(self, tmp_db):
        """Values starting with = + - @ should be sanitized to prevent
        formula injection. Post-v24: uses canonical ``country`` for the
        second injection vector (previously ``owner_name``, now dropped).
        """
        cases_db.insert_case({
            'mark_text': '=CMD|calc',
            'country': '+dangerous',
            'exp_date_is_na': 1,
        })

        out = tmp_db / 'export.xlsx'
        export_cases(out)

        df = pd.read_excel(out, engine='openpyxl')
        malicious_row = df[df['Mark text'] == "'=CMD|calc"]
        assert len(malicious_row) == 1
        dangerous_row = df[df['COUNTRIES OF REGISTRARY'] == "'+dangerous"]
        assert len(dangerous_row) == 1

    def test_export_retries_replace_on_transient_lock(self, tmp_db, monkeypatch):
        from modules import excel_exporter as excel_exporter_module

        out = tmp_db / 'retry-export.xlsx'
        real_replace = excel_exporter_module.os.replace
        attempts = {'n': 0}

        def _flaky_replace(src, dst):
            attempts['n'] += 1
            if attempts['n'] < 3:
                raise PermissionError(
                    '[WinError 32] The process cannot access the file '
                    'because it is being used by another process'
                )
            return real_replace(src, dst)

        monkeypatch.setattr(excel_exporter_module.os, 'replace', _flaky_replace)
        monkeypatch.setattr(excel_exporter_module.time, 'sleep', lambda *_: None)

        count = export_cases(out)
        assert count == 2
        assert attempts['n'] == 3
        assert out.exists()

    def test_export_locked_target_reports_open_file_and_cleans_tmp(
        self, tmp_db, monkeypatch,
    ):
        from modules import excel_exporter as excel_exporter_module

        out = tmp_db / 'locked-export.xlsx'

        def _locked_replace(_src, _dst):
            raise PermissionError(
                '[WinError 32] The process cannot access the file '
                'because it is being used by another process'
            )

        monkeypatch.setattr(excel_exporter_module.os, 'replace', _locked_replace)
        monkeypatch.setattr(excel_exporter_module.time, 'sleep', lambda *_: None)

        with pytest.raises(PermissionError, match='open in another program'):
            export_cases(out)

        leftovers = list(tmp_db.glob(f'.{out.stem}.tmp.*{out.suffix}'))
        assert leftovers == [], f'tmp files leaked after locked export: {leftovers!r}'

    def test_export_tmp_write_permission_error_reports_folder_access(
        self, tmp_db, monkeypatch,
    ):
        from modules import excel_exporter as excel_exporter_module

        out = tmp_db / 'permission-export.xlsx'

        def _deny_write(_df, _headers, _path):
            raise PermissionError(13, 'Permission denied', 'blocked.tmp')

        monkeypatch.setattr(
            excel_exporter_module,
            '_write_excel_workbook',
            _deny_write,
        )

        with pytest.raises(PermissionError, match='selected folder'):
            export_cases(out)

        leftovers = list(tmp_db.glob(f'.{out.stem}.tmp.*{out.suffix}'))
        assert leftovers == [], f'tmp files leaked after denied export: {leftovers!r}'
