"""Step 18: file_manager.CASE_FILES_DIR proxies through utils.files_root."""

from pathlib import Path

from modules import file_manager
from utils import files_root, helpers


def test_root_returns_local_in_standalone(monkeypatch):
    monkeypatch.setattr(files_root, "get", lambda: Path("C:/standalone"))
    assert str(file_manager.CASE_FILES_DIR) == "C:\\standalone"


def test_truediv_uses_active_root(monkeypatch):
    monkeypatch.setattr(files_root, "get", lambda: Path("C:/foo"))
    p = file_manager.CASE_FILES_DIR / "42"
    assert p == Path("C:/foo/42")


def test_default_resolves_to_helpers_case_files_dir(monkeypatch, tmp_path):
    """Without app_config, files_root.get() returns CASE_FILES_DIR.

    Pre-F-001: this test called ``app_config.reset_for_tests()`` (cache
    clear only) and assumed no config file existed on the developer's
    machine. On any machine that HAS a real app_config.json (e.g. the
    BRAI29 server install), the assertion failed because the
    server-role branch returned the configured ``files_root_local``.
    Post-F-001 the test force-redirects ``CONFIG_PATH`` to a
    non-existent temp path so the "no config" precondition is
    actually satisfied.
    """
    from utils import app_config
    # Force a genuine "no config on disk" state regardless of the
    # developer's real environment.
    monkeypatch.setattr(app_config, 'CONFIG_PATH', tmp_path / 'absent.json')
    app_config.invalidate_cache()
    assert files_root.get() == helpers.CASE_FILES_DIR
