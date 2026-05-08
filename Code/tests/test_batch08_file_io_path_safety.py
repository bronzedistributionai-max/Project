"""Batch 08 — File I/O & Path Safety regression tests.

Covers Snake.md findings 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8,
7.9, 7.10, 7.11, 7.12, 7.13, 7.17, 7.18, 7.21, 7.22, 7.24.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest


# ── 7.1 + 7.2 — path_safety helpers ──────────────────────────────────────
def test_sanitize_user_filename_rejects_reserved_basenames():
    from utils.path_safety import sanitize_user_filename, UnsafeFilenameError
    for bad in ('CON', 'con.txt', 'PRN.PDF', 'LPT1', 'AUX.png'):
        with pytest.raises(UnsafeFilenameError):
            sanitize_user_filename(bad)


def test_sanitize_user_filename_rejects_traversal_and_ads():
    from utils.path_safety import sanitize_user_filename, UnsafeFilenameError
    for bad in ('../evil', 'foo/bar', 'foo\\bar', 'logo:evil', 'foo\x00bar'):
        with pytest.raises(UnsafeFilenameError):
            sanitize_user_filename(bad)


def test_sanitize_user_filename_rejects_trailing_dot_or_space():
    from utils.path_safety import sanitize_user_filename, UnsafeFilenameError
    for bad in ('evil.pdf.', 'legit.pdf ', 'trailing\t'):
        with pytest.raises(UnsafeFilenameError):
            sanitize_user_filename(bad)


def test_sanitize_user_filename_accepts_normal_names():
    from utils.path_safety import sanitize_user_filename
    for ok in ('invoice_2026.pdf', 'شعار-العلامة.png', 'Al-Rashid.pdf'):
        assert sanitize_user_filename(ok) == ok


def test_sanitize_user_filename_normalises_nfd_to_nfc():
    """M6 hardening: ``café.pdf`` typed on macOS arrives decomposed
    (``cafe`` + U+0301 COMBINING ACUTE ACCENT) while the Windows-side
    copy of the same filename is composed (U+00E9). Without NFC
    normalisation, pasting both creates two distinct filenames on the
    SMB share that look identical in Explorer — the second silently
    overwrites the first on a case-insensitive share. The sanitizer
    must emit the canonical composed form regardless of input."""
    from utils.path_safety import sanitize_user_filename
    import unicodedata
    nfd = 'cafe\u0301.pdf'              # decomposed: 'cafe' + combining accent
    nfc = 'café.pdf'                    # composed: single code point for 'é'
    # Sanity: the two strings actually differ at the byte level.
    assert nfd != nfc
    # Both must land on the same canonical output.
    assert sanitize_user_filename(nfd) == nfc
    assert sanitize_user_filename(nfc) == nfc
    # The returned value is already in NFC (idempotent under another pass).
    out = sanitize_user_filename(nfd)
    assert unicodedata.normalize('NFC', out) == out


def test_is_safe_subfolder_name_accepts_word_chars():
    from utils.path_safety import is_safe_subfolder_name
    assert is_safe_subfolder_name('receipts_certificates')
    assert is_safe_subfolder_name('ip_office_extract')


def test_is_safe_subfolder_name_rejects_attacks():
    from utils.path_safety import is_safe_subfolder_name
    for bad in ('', '..', 'foo/bar', 'foo\\bar', 'logo:stream', 'foo\x00', 'CON'):
        assert not is_safe_subfolder_name(bad), f'accepted unsafe: {bad!r}'


# ── 7.5 — _create_backup contract ────────────────────────────────────────
# F-38 fix (2026-04-19) supersedes the legacy 7.5 contract: the original
# rule was "_create_backup failure path returns ''" (silent continuation).
# F-38 reverses this — the failure of BOTH primary AND fallback layers now
# raises ``BackupRequiredError`` so the caller cannot silently import
# without a rollback path.
def test_create_backup_raises_BackupRequiredError_on_dual_failure(monkeypatch):
    """F-38: pre-fix returned ''; post-fix raises BackupRequiredError when
    BOTH the primary BACKUPS_DIR and the %TEMP% fallback fail.

    Behavioral test: monkeypatch ``_do_atomic_backup`` to always raise,
    forcing both layers to fail, then assert the exception type + that
    primary_error / fallback_error are populated.
    """
    from modules import import_writer

    # The exception class must be a module-level export so higher-level
    # callers (server-side dispatch, UI handlers) can ``except`` it.
    assert hasattr(import_writer, 'BackupRequiredError'), (
        'F-38: BackupRequiredError must be a module-level export.'
    )

    call_log: list[str] = []

    def _always_fail(conn, backups_dir):
        # ``conn`` is part of the signature for monkeypatch compatibility
        # with the real ``_do_atomic_backup``; the stub doesn't read from it.
        del conn
        call_log.append(str(backups_dir))
        raise OSError(f'simulated disk-full at {backups_dir}')

    monkeypatch.setattr(import_writer, '_do_atomic_backup', _always_fail)

    # conn is irrelevant — we replaced the only function that uses it.
    with pytest.raises(import_writer.BackupRequiredError) as excinfo:
        import_writer._create_backup(conn=None)

    err = excinfo.value
    assert err.primary_error, (
        'F-38: BackupRequiredError must carry primary_error for diagnostics.'
    )
    assert err.fallback_error, (
        'F-38: BackupRequiredError must carry fallback_error for diagnostics.'
    )
    # Two locations must have been tried — primary first, then fallback.
    assert len(call_log) == 2, (
        f'F-38: expected 2 backup attempts (primary + fallback), got {call_log}'
    )
    # The two attempts must be distinct paths (primary != fallback).
    assert call_log[0] != call_log[1], (
        f'F-38: primary and fallback locations must differ, got {call_log}'
    )


def test_F38_patch_BackupRequired_translated_to_ImportFailed_with_clear_message(monkeypatch):
    """F-38 patch (2026-04-19): when BOTH primary and fallback backups
    fail, ``import_writer.write`` must translate BackupRequiredError
    into ImportFailedError carrying a USER-ACTIONABLE message. Pre-
    patch: BackupRequiredError bubbled up through the RPC / UI layer
    as a generic exception, leaving the user with "Import failed" and
    no clue what to fix.

    The translation must preserve the original cause via ``__cause__``
    so support / debugging can still reach the underlying error.
    """
    from modules import import_writer

    monkeypatch.setattr(
        import_writer, '_do_atomic_backup',
        lambda conn, backups_dir: (_ for _ in ()).throw(
            OSError(f'simulated dual failure at {backups_dir}')
        ),
    )

    # Build the smallest possible inputs that reach _create_backup —
    # ImportReport with no rows + a stub conn. write() must call
    # _create_backup early enough that we hit the patched failure
    # without exercising the rest of the pipeline.
    #
    # Why a fake conn instead of database.get_connection(): the audit
    # conftest guard (_prevent_prod_db_usage) forbids touching the real
    # DB without an isolated path; the patched _do_atomic_backup never
    # reads the conn, so a sentinel object is sufficient.
    class _StubConn:
        def execute(self, *_a, **_kw):
            class _C:
                def fetchone(self):
                    return (0,)
            return _C()

    monkeypatch.setattr(
        import_writer.database, 'get_connection',
        lambda: _StubConn(),
    )

    # Settings get_int for IMPORT_BATCH_SIZE — return a sane default.
    from modules import settings_db
    monkeypatch.setattr(settings_db, 'get_int', lambda _key: 100)

    from modules.import_writer import ImportReport
    # ONE row in `new` so write() doesn't take the early-return path
    # (Stage 0: empty-report shortcut). The row never gets written —
    # _create_backup raises before Stage 2 runs.
    report = ImportReport(
        new=[{'mark_text': 'TEST'}],
        duplicate=[], invalid=[], warnings=[], fixable_items=[],
    )

    with pytest.raises(import_writer.ImportFailedError) as excinfo:
        import_writer.write(report, on_duplicate='skip', scope='trademarks')

    err = excinfo.value
    msg_lower = str(err).lower()
    # The message must guide the user to the fix — disk / antivirus /
    # permissions are the realistic root causes operators see.
    assert 'backup' in msg_lower, (
        f'F-38 patch regressed: ImportFailedError message lost the "backup" '
        f'keyword. User cannot search support docs without it. Got: {err!r}'
    )
    assert any(kw in msg_lower for kw in ('disk', 'antivirus', 'permission')), (
        f'F-38 patch regressed: ImportFailedError lost the actionable '
        f'remediation hint. Got: {err!r}'
    )
    # __cause__ must preserve the BackupRequiredError chain for support.
    assert isinstance(err.__cause__, import_writer.BackupRequiredError), (
        f'F-38 patch regressed: exception chain broken — support cannot '
        f'reach the underlying error. __cause__={err.__cause__!r}'
    )


def test_create_backup_falls_back_to_temp_on_primary_failure(monkeypatch):
    """F-38: primary failure must transparently fall back to %TEMP% with
    a BACKUP_FALLBACK_USED event published — no exception raised.

    This is the common-case path that prevents F-38 escalation dialogs
    from firing too often (BACKUPS_DIR full is a frequent operator issue;
    %TEMP% almost always has room).
    """
    from modules import import_writer
    from utils import event_bus
    from utils.setting_keys import Events

    call_count = {'n': 0}

    def _fail_primary_succeed_fallback(conn, backups_dir):
        # ``conn`` is part of the signature for monkeypatch compatibility.
        del conn
        call_count['n'] += 1
        if call_count['n'] == 1:
            # Simulate primary failure
            raise OSError('simulated primary failure')
        # Fallback succeeds — return a fake path
        return str(backups_dir / 'pre_import_fake.db')

    monkeypatch.setattr(
        import_writer, '_do_atomic_backup', _fail_primary_succeed_fallback,
    )

    captured_events: list = []

    def _capture(payload):
        captured_events.append(payload)

    event_bus.subscribe(Events.BACKUP_FALLBACK_USED, _capture)
    try:
        result = import_writer._create_backup(conn=None)
    finally:
        event_bus.unsubscribe(Events.BACKUP_FALLBACK_USED, _capture)

    assert result, 'F-38: fallback success must return the fallback path.'
    assert call_count['n'] == 2, (
        f'F-38: expected 2 attempts (primary fail + fallback ok), got {call_count["n"]}'
    )
    assert len(captured_events) == 1, (
        f'F-38: BACKUP_FALLBACK_USED must be published exactly once, got '
        f'{len(captured_events)} events.'
    )
    payload = captured_events[0]
    assert 'fallback_path' in payload, payload
    assert 'primary_error' in payload, payload


# ── 7.6 — iCal atomic write + retry ──────────────────────────────────────
def test_ical_export_cleans_tmp_on_write_failure(tmp_path, monkeypatch):
    from modules import ical_exporter

    target = tmp_path / 'events.ics'
    tmp = tmp_path / 'events.ics.tmp'
    # Monkey-patch Path.write_text to raise mid-way.
    orig_write = Path.write_text

    def _bad_write(self, *args, **kwargs):
        # Simulate a disk-full halfway through.
        Path(str(self)).touch()  # create the tmp file
        raise OSError('disk full simulated')

    monkeypatch.setattr(Path, 'write_text', _bad_write)
    with pytest.raises((OSError, RuntimeError)):
        ical_exporter.export_cases([], target)
    # Tmp should have been cleaned up.
    assert not tmp.exists()
    # Restore for the fixture's teardown.
    monkeypatch.setattr(Path, 'write_text', orig_write)


# ── 7.7 — iCal UTF-8 octet folding ───────────────────────────────────────
def test_ical_fold_line_uses_byte_count():
    from modules.ical_exporter import _fold_line
    # 80 Arabic characters = 160 UTF-8 bytes. Must fold.
    arabic = 'ش' * 80
    folded = _fold_line(arabic)
    # Every folded segment must be decodable (no split codepoints).
    for seg in folded.split('\r\n '):
        seg.encode('utf-8')  # must not raise
    assert '\r\n ' in folded


def test_ical_fold_line_short_text_unchanged():
    from modules.ical_exporter import _fold_line
    short = 'hello world'
    assert _fold_line(short) == short


# ── 7.8 — iCal UID includes scope + hash ─────────────────────────────────
def test_ical_uid_includes_scope_and_hash(fresh_db):
    from modules import cases_db, ical_exporter
    import tempfile
    cid = cases_db.insert_case({
        'mark_text': 'UID_TEST',
        'country': 'US',
        'exp_date': '2099-12-31',
    })
    cases = cases_db.get_all_with_status()
    target = [c for c in cases if c['id'] == cid]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'events.ics'
        ical_exporter.export_cases(target, out)
        body = out.read_text(encoding='utf-8')
    assert f'case-trademarks-{cid}-' in body, (
        'iCal UID must include scope and hash segments — 7.8 regressed.'
    )
    m = re.search(rf'case-trademarks-{cid}-([0-9a-f]+)@', body)
    assert m and len(m.group(1)) == 10, 'UID hash must be 10 hex chars'


# ── 7.11 — delete_case_folder truthful return ────────────────────────────
def test_delete_case_folder_returns_true_on_missing_folder(tmp_path, monkeypatch):
    from modules import file_manager
    monkeypatch.setattr(file_manager, 'CASE_FILES_DIR', tmp_path)
    assert file_manager.delete_case_folder(9999) is True


def test_delete_case_folder_returns_false_when_rmtree_leaves_folder(
    tmp_path, monkeypatch,
):
    """If ``rmtree`` swallows an error and the folder survives, we must
    report False so the caller can retry."""
    from modules import file_manager

    monkeypatch.setattr(file_manager, 'CASE_FILES_DIR', tmp_path)
    folder = tmp_path / '42'
    folder.mkdir()
    (folder / 'stub.txt').write_text('data', encoding='utf-8')

    import shutil as _shutil
    orig_rmtree = _shutil.rmtree

    def _fake_rmtree(_path, *args, **kwargs):
        # No-op: simulate rmtree silently failing (Explorer grip).
        return None

    monkeypatch.setattr(file_manager.shutil, 'rmtree', _fake_rmtree)
    try:
        assert file_manager.delete_case_folder(42) is False
    finally:
        monkeypatch.setattr(file_manager.shutil, 'rmtree', orig_rmtree)
        _shutil.rmtree(folder, ignore_errors=True)


# ── 7.12 + 7.13 — dr_drill streaming + WAL/SHM ───────────────────────────
def test_dr_drill_uses_streaming_copy():
    from scripts import dr_drill
    src = inspect.getsource(dr_drill.run_drill)
    assert 'shutil.copyfile' in src or '_shutil.copyfile' in src
    # Sibling WAL/SHM copy must be present.
    assert '-wal' in src and '-shm' in src
    assert 'wal_checkpoint' in src


# ── 7.18 — setup_logging thread-safe ─────────────────────────────────────
def test_setup_logging_uses_module_lock():
    from utils import logger
    assert hasattr(logger, '_setup_lock')


# ── 7.17 — retry rotate handler ──────────────────────────────────────────
def test_retry_rotating_handler_exists():
    from utils import logger
    assert hasattr(logger, '_RetryRotatingFileHandler')


def test_retry_handler_tries_multiple_times(tmp_path):
    from utils.logger import _RetryRotatingFileHandler
    log_path = tmp_path / 'r.log'
    handler = _RetryRotatingFileHandler(
        str(log_path), maxBytes=10, backupCount=1, encoding='utf-8',
    )
    try:
        calls: list[int] = []
        # Monkey-patch the parent's doRollover to raise then succeed.
        attempt = {'n': 0}

        def _flaky_rollover(self):
            attempt['n'] += 1
            calls.append(attempt['n'])
            if attempt['n'] < 3:
                raise PermissionError('locked')
            # Success on the 3rd try: touch the backup to satisfy the API.
            (tmp_path / 'r.log.1').touch()

        import logging.handlers as _h
        orig = _h.RotatingFileHandler.doRollover
        _h.RotatingFileHandler.doRollover = _flaky_rollover
        try:
            handler.doRollover()
        finally:
            _h.RotatingFileHandler.doRollover = orig
        assert len(calls) == 3
    finally:
        handler.close()


def test_retry_handler_cooldown_suppresses_repeated_rollovers(tmp_path):
    """After all retries are exhausted, a cool-down window must silence
    ``shouldRollover`` so subsequent emits don't re-enter the retry loop
    on every log line (5 × retries × 100 ms on a busy logger turns into
    a steady-state CPU burn). Recovery must still be possible: once the
    cool-down expires, normal rotation resumes."""
    import time as _t
    import logging
    from utils.logger import _RetryRotatingFileHandler
    log_path = tmp_path / 'cool.log'
    handler = _RetryRotatingFileHandler(
        str(log_path), maxBytes=10, backupCount=1, encoding='utf-8',
    )
    # Shrink the window so the test is fast but still meaningful.
    handler._ROLLOVER_COOLDOWN_SECONDS = 0.2
    handler._MAX_ROLLOVER_RETRIES = 2
    handler._ROLLOVER_RETRY_DELAY = 0.001
    try:
        import logging.handlers as _h
        orig = _h.RotatingFileHandler.doRollover

        def _always_fails(self):
            raise PermissionError('[WinError 32] locked by test')

        _h.RotatingFileHandler.doRollover = _always_fails
        try:
            # First call trips the retries and arms the cool-down.
            handler.doRollover()
        finally:
            _h.RotatingFileHandler.doRollover = orig
        assert handler._rollover_cooldown_until > _t.monotonic(), (
            'cool-down must be armed after exhausted retries'
        )
        # While the cool-down is active, shouldRollover returns 0/False
        # even if the file is oversized.
        record = logging.LogRecord(
            name='t', level=logging.INFO, pathname='', lineno=0,
            msg='x' * 4096, args=None, exc_info=None,
        )
        assert handler.shouldRollover(record) == 0, (
            'cool-down failed to suppress shouldRollover'
        )
        # After the cool-down expires, shouldRollover delegates to the
        # parent implementation again so recovery is automatic.
        _t.sleep(0.25)
        # Force a condition where rollover should happen (file > maxBytes).
        with open(log_path, 'ab') as f:
            f.write(b'x' * 64)
        assert handler.shouldRollover(record) != 0, (
            'cool-down did not release after its window'
        )
    finally:
        handler.close()


# ── 7.24 — Excel exporter zero-width sanitise ────────────────────────────
def test_excel_exporter_sanitises_zero_width_prefix():
    from modules.excel_exporter import _sanitize_cell
    # U+FEFF BOM + =CMD() — must be flagged as a formula.
    assert _sanitize_cell('\ufeff=CMD()').startswith("'")
    # U+200B zero-width space + =
    assert _sanitize_cell('\u200b=1+1').startswith("'")
    # U+00A0 non-breaking space + = → normalised to space
    assert _sanitize_cell('\u00a0=A1').startswith("'")
    # Legitimate text unchanged.
    assert _sanitize_cell('Al-Rashid Holdings') == 'Al-Rashid Holdings'
    assert _sanitize_cell('=') == "'="


# ── 7.21 — copy_files uuid collision fallback ────────────────────────────
def test_copy_files_falls_back_to_uuid_on_many_collisions():
    from modules import file_manager
    src = inspect.getsource(file_manager.copy_files)
    assert 'uuid.uuid4' in src or '_uuid.uuid4' in src


# ── 7.22 — orphan folder uses ctime on Windows ───────────────────────────
def test_cleanup_orphaned_folders_uses_ctime_on_windows():
    from modules import file_manager
    src = inspect.getsource(file_manager.cleanup_orphaned_folders)
    assert 'st_ctime' in src


# ── 7.9 + 7.10 — Excel importer drops raw formula strings ────────────────
def test_clean_value_drops_raw_formula_strings():
    from modules.excel_importer import _clean_value
    assert _clean_value('=TODAY()') is None
    assert _clean_value('=SUM(A1:A5)') is None
    # Legitimate strings that happen to contain '=' pass through.
    assert _clean_value('formula = x+y') == 'formula = x+y'
    assert _clean_value('value=1') == 'value=1'
    # A bare '=' is ambiguous — the guard only fires on length > 1.
    assert _clean_value('=') == '='


def test_F37_clean_value_appends_to_formula_cells_out():
    """F-37: when ``formula_cells_out`` is provided, every scrubbed
    formula must be recorded as a dict so the caller can surface it
    to the UI. Pre-fix: the scrub was only logged at WARNING level —
    invisible to non-technical end users in a production GUI.
    """
    from modules.excel_importer import _clean_value

    drops: list[dict] = []
    result = _clean_value(
        '=VLOOKUP(A1,Sheet2,2,0)',
        formula_cells_out=drops,
        _row_idx=42,
        _column='status',
    )

    assert result is None, (
        'F-37: formula scrubbing semantic must be preserved (returns None).'
    )
    assert len(drops) == 1, (
        f'F-37: formula_cells_out must receive one entry per scrub, got {drops!r}'
    )
    entry = drops[0]
    assert entry['row_index'] == 42, entry
    assert entry['column'] == 'status', entry
    assert '=VLOOKUP' in entry['sample'], entry


def test_F37_clean_value_no_list_means_no_tracking():
    """F-37: backward-compat — callers that don't opt in (default None)
    see legacy behaviour: scrub + log + return None, no other side-effect.
    """
    from modules.excel_importer import _clean_value
    # No formula_cells_out → no AttributeError, no crash, just None return.
    assert _clean_value('=TODAY()') is None


def test_F37_read_file_forwards_formula_cells_out_to_clean_value(
    tmp_path, monkeypatch,
):
    """F-37 integration: ``read_file`` must forward the ``formula_cells_out``
    sink down into ``_clean_value`` so formula scrubs propagate up.

    Why monkeypatch ``pd.read_excel``: actually reading an .xlsx with
    formulas relies on Excel-side caching to surface the formula AS a
    string — openpyxl-written test fixtures yield ``NaN`` instead because
    pandas interprets unevaluated formula objects as missing. The contract
    we need to verify is mechanical (sink propagation), not openpyxl's
    formula-rendering quirks. A DataFrame stub gives us deterministic
    formula-string input to feed _clean_value.
    """
    import pandas as pd
    import openpyxl
    from modules import excel_importer

    # Minimal real xlsx so the path-safety / size checks at the top of
    # read_file pass without modification.
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['name', 'status'])
    ws.append(['placeholder', 'placeholder'])
    src = tmp_path / 'sample.xlsx'
    wb.save(src)

    # Stub pd.read_excel ONCE — return a DataFrame whose 'status' column
    # contains a literal formula string (the Excel-cached scenario).
    real_read_excel = pd.read_excel
    call_count = {'n': 0}

    def _stub_read_excel(*args, **kwargs):
        call_count['n'] += 1
        # The first call (nrows=0) is the headers probe — let it pass through.
        if kwargs.get('nrows') == 0:
            return real_read_excel(*args, **kwargs)
        # Subsequent call is the data read — return our crafted frame.
        return pd.DataFrame({
            'name': ['Alice', 'Bob'],
            'status': ['=VLOOKUP(A1,B,2,0)', 'Active'],
        })

    monkeypatch.setattr(pd, 'read_excel', _stub_read_excel)

    drops: list[dict] = []
    rows = excel_importer.read_file(src, formula_cells_out=drops)

    assert len(rows) == 2, f'Expected 2 data rows, got {rows!r}'
    assert len(drops) == 1, (
        f'F-37: read_file must forward formula_cells_out — expected 1 '
        f'drop, got {drops!r}'
    )
    assert drops[0]['column'] == 'status', drops[0]
    assert '=VLOOKUP' in drops[0]['sample'], drops[0]
    assert drops[0]['row_index'] == 0, drops[0]


def test_F37_read_file_no_sink_means_no_crash(tmp_path, monkeypatch):
    """F-37 backward-compat: read_file MUST NOT require formula_cells_out.
    Default-None callers (existing UI, legacy scripts) must keep working.
    """
    import pandas as pd
    import openpyxl
    from modules import excel_importer

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['name', 'status'])
    ws.append(['placeholder', 'placeholder'])
    src = tmp_path / 'sample.xlsx'
    wb.save(src)

    real_read_excel = pd.read_excel

    def _stub_read_excel(*args, **kwargs):
        if kwargs.get('nrows') == 0:
            return real_read_excel(*args, **kwargs)
        return pd.DataFrame({
            'name': ['Alice'],
            'status': ['=TODAY()'],  # formula will be scrubbed silently (legacy)
        })

    monkeypatch.setattr(pd, 'read_excel', _stub_read_excel)

    # No formula_cells_out — must not raise, scrub still happens.
    rows = excel_importer.read_file(src)
    assert len(rows) == 1
    assert rows[0]['status'] is None  # scrubbed
