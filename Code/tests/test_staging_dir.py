"""Step 24 / R2-11: STAGING_DIR constant + ensure_dirs() creates it.

Also covers F-002 (2026-04-22) — ensure_dirs now fails LOUD instead of
silent-logging-and-returning. Tests below pin the three invariants:
  * happy path still creates every required directory
  * a single ``mkdir`` failure MUST raise DataDirectoryError with the
    offending path preserved for the caller
  * later directories MUST NOT be attempted after the first failure
    (fail-fast — otherwise the caller's log would list multiple errors
    when the root cause is a single permission / disk problem)
"""

from pathlib import Path

import pytest

from utils import helpers


def test_staging_dir_constant_exists():
    assert hasattr(helpers, "STAGING_DIR")
    assert helpers.STAGING_DIR.name == "_staging"
    assert helpers.STAGING_DIR.parent == helpers.DATA_DIR


def test_ensure_dirs_creates_staging(tmp_path, monkeypatch):
    fake_base = tmp_path / "base"
    fake_data = fake_base / "data"
    fake_staging = fake_data / "_staging"
    monkeypatch.setattr(helpers, "BASE_DIR", fake_base)
    monkeypatch.setattr(helpers, "DATA_DIR", fake_data)
    monkeypatch.setattr(helpers, "BACKUPS_DIR", fake_data / "backups")
    monkeypatch.setattr(helpers, "CASE_FILES_DIR", fake_data / "case_files")
    monkeypatch.setattr(helpers, "STAGING_DIR", fake_staging)
    helpers.ensure_dirs()
    assert fake_staging.exists()


# ── F-002 (2026-04-22) — fail-loud on mkdir failure ─────────────────────

def test_ensure_dirs_raises_data_directory_error_on_mkdir_failure(
    tmp_path, monkeypatch,
):
    """Pre-fix ``ensure_dirs`` logged and returned on mkdir failure,
    leaving ``main()`` to advance into ``database.initialize`` on a
    broken directory tree. Post-fix MUST raise
    :class:`helpers.DataDirectoryError` carrying the failing path so
    the caller can branch on it specifically (main aborts startup;
    tests pin the class + path).
    """
    fake_base = tmp_path / "base"
    fake_data = fake_base / "data"
    monkeypatch.setattr(helpers, "BASE_DIR", fake_base)
    monkeypatch.setattr(helpers, "DATA_DIR", fake_data)
    monkeypatch.setattr(helpers, "BACKUPS_DIR", fake_data / "backups")
    monkeypatch.setattr(helpers, "CASE_FILES_DIR", fake_data / "case_files")
    monkeypatch.setattr(helpers, "STAGING_DIR", fake_data / "_staging")

    # Patch Path.mkdir to raise for ONE specific path — the DATA_DIR —
    # so we can assert DataDirectoryError attributes the failure to it.
    real_mkdir = Path.mkdir
    target = fake_data

    def _selective_mkdir(self, *a, **kw):
        if Path(self).resolve() == target.resolve():
            raise PermissionError("simulated locked-down DATA_DIR")
        return real_mkdir(self, *a, **kw)

    monkeypatch.setattr(Path, "mkdir", _selective_mkdir)

    with pytest.raises(helpers.DataDirectoryError) as excinfo:
        helpers.ensure_dirs()

    # Path attribute must name the exact directory that failed — not
    # a blanket "data-dir setup failed" string the operator must
    # cross-reference with source code.
    assert excinfo.value.path.resolve() == target.resolve()
    # Original exception is preserved for forensics + tailored UX.
    assert isinstance(excinfo.value.__cause__, PermissionError)
    assert "locked-down" in str(excinfo.value.__cause__)


def test_ensure_dirs_stops_at_first_failure_fail_fast(tmp_path, monkeypatch):
    """When an early directory fails, later ``mkdir`` calls MUST NOT
    run. Pre-fix we would have continued trying every mkdir and logged
    "failed to create data directories" with only the LAST exception
    caught, hiding earlier failures; the fail-fast contract keeps the
    error attribution unambiguous.
    """
    fake_base = tmp_path / "base"
    fake_data = fake_base / "data"
    fake_backups = fake_data / "backups"
    fake_case_files = fake_data / "case_files"
    fake_staging = fake_data / "_staging"
    monkeypatch.setattr(helpers, "BASE_DIR", fake_base)
    monkeypatch.setattr(helpers, "DATA_DIR", fake_data)
    monkeypatch.setattr(helpers, "BACKUPS_DIR", fake_backups)
    monkeypatch.setattr(helpers, "CASE_FILES_DIR", fake_case_files)
    monkeypatch.setattr(helpers, "STAGING_DIR", fake_staging)

    # First mkdir (BASE_DIR) raises; none of the later four should run.
    real_mkdir = Path.mkdir
    calls: list[str] = []

    def _spy_mkdir(self, *a, **kw):
        calls.append(str(Path(self).resolve()))
        if Path(self).resolve() == fake_base.resolve():
            raise PermissionError("simulated base failure")
        return real_mkdir(self, *a, **kw)

    monkeypatch.setattr(Path, "mkdir", _spy_mkdir)

    with pytest.raises(helpers.DataDirectoryError):
        helpers.ensure_dirs()

    # Exactly one mkdir call recorded (BASE_DIR) — the rest must NOT
    # have been attempted.
    assert len(calls) == 1
    assert Path(calls[0]).resolve() == fake_base.resolve()
    # And the downstream directories remain uncreated — nothing to
    # clean up, nothing to fool a later step into thinking it has
    # working state.
    for downstream in (fake_data, fake_backups, fake_case_files, fake_staging):
        assert not downstream.exists()


def test_data_directory_error_message_contains_actionable_context(tmp_path, monkeypatch):
    """The error message MUST identify the path AND the underlying
    exception class. Operators triaging a support ticket should be able
    to infer "PermissionError on X" vs "FileNotFoundError on Y" from
    the message alone, without opening the log file.
    """
    fake_base = tmp_path / "base"
    monkeypatch.setattr(helpers, "BASE_DIR", fake_base)
    monkeypatch.setattr(helpers, "DATA_DIR", fake_base / "data")
    monkeypatch.setattr(helpers, "BACKUPS_DIR", fake_base / "data" / "backups")
    monkeypatch.setattr(helpers, "CASE_FILES_DIR", fake_base / "data" / "case_files")
    monkeypatch.setattr(helpers, "STAGING_DIR", fake_base / "data" / "_staging")

    real_mkdir = Path.mkdir

    def _raising_mkdir(self, *a, **kw):
        if Path(self).resolve() == fake_base.resolve():
            raise OSError(28, "No space left on device")  # ENOSPC
        return real_mkdir(self, *a, **kw)

    monkeypatch.setattr(Path, "mkdir", _raising_mkdir)

    with pytest.raises(helpers.DataDirectoryError) as excinfo:
        helpers.ensure_dirs()

    msg = str(excinfo.value)
    assert str(fake_base) in msg, (
        f"error message must name the failing path — got: {msg!r}"
    )
    assert "OSError" in msg, (
        f"error message must name the underlying exception class — "
        f"got: {msg!r}"
    )
    assert "No space left" in msg, (
        f"error message must include the OS error detail — got: {msg!r}"
    )
