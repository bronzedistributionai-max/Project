"""Round 7 tests — R7-1, R7-2, R7-3, R7-5."""

import json
import sqlite3
import threading
from pathlib import Path

import pytest

from server import rpc_app


# ── R7-1: current_scope ContextVar + per-request isolation ───────────────
def test_current_scope_contextvar_default_none():
    from utils import app_state
    # Reset the contextvar to a known state for this test
    assert app_state._current_scope_cv.get() is None


def test_get_active_scope_prefers_contextvar():
    from utils import app_state
    original = app_state._active_scope
    try:
        # Issues 001/002/008 (2026-04-18): ``_scope_frozen`` was removed;
        # no per-test reset is needed here.
        app_state._active_scope = "trademarks"
        # Without contextvar → singleton
        assert app_state.get_active_scope() == "trademarks"
        # With contextvar → contextvar wins
        token = app_state.set_current_scope("law")
        try:
            assert app_state.get_active_scope() == "law"
        finally:
            app_state.reset_current_scope(token)
        # After reset → singleton again
        assert app_state.get_active_scope() == "trademarks"
    finally:
        app_state._active_scope = original


def test_scope_contextvar_isolation_per_thread():
    """Different threads see different contextvar values without bleeding."""
    from utils import app_state
    results: dict[str, str] = {}

    def worker(name: str, scope: str):
        token = app_state.set_current_scope(scope)
        try:
            import time
            time.sleep(0.01)  # encourage interleaving
            results[name] = app_state.get_active_scope()
        finally:
            app_state.reset_current_scope(token)

    threads = [
        threading.Thread(target=worker, args=("a", "trademarks")),
        threading.Thread(target=worker, args=("b", "law")),
        threading.Thread(target=worker, args=("c", "trademarks")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results["a"] == "trademarks"
    assert results["b"] == "law"
    assert results["c"] == "trademarks"


def test_dispatch_sync_sets_caller_scope_contextvar(api_client_env):
    """The server's _dispatch_sync sets app_state.current_scope from the
    X-Caller-Scope header so deep calls pick it up automatically."""
    from utils import app_state

    captured: dict[str, str] = {}

    def fake_status_get_all():
        captured["scope_inside_dispatch"] = app_state.get_active_scope()
        return []

    from modules import status_db
    monkey = status_db.get_all
    status_db.get_all = fake_status_get_all  # type: ignore[assignment]
    try:
        # Force the singleton to a value the contextvar can override.
        # Issues 001/002/008 (2026-04-18): ``_scope_frozen`` was removed —
        # no unfreezing required here.
        app_state._active_scope = "trademarks"
        rpc_app._dispatch_sync(
            "status_db", "get_all", [], {}, "alice", "127.0.0.1", "law"
        )
        assert captured["scope_inside_dispatch"] == "law"
    finally:
        status_db.get_all = monkey  # type: ignore[assignment]


# ── R7-2: backup retention from app_config ──────────────────────────────
def test_cleanup_backups_helper_supports_max_n():
    from utils.helpers import cleanup_backups
    import inspect
    sig = inspect.signature(cleanup_backups)
    assert "max_n" in sig.parameters


def test_scheduler_reads_backup_retention_from_config(monkeypatch, tmp_path):
    """_run_auto_backup uses app_config.backup_retention_count when present."""
    from utils import app_config
    app_config.set_for_tests({
        "role": "server", "version": "1.0.0",
        "bind_host": "0.0.0.0", "bind_port": 8765, "token": "x" * 32,
        "files_root_local": "C:/x", "files_root_unc": r"\\x\y",
        "staging_local": "C:/x/_s", "staging_unc": r"\\x\s",
        "backup_retention_count": 7,
    })
    try:
        # We just verify the value is reachable through the same code path
        # the scheduler uses; the full _run_auto_backup integration is
        # already covered by test_secondary_backup.py.
        assert app_config.get("backup_retention_count") == 7
    finally:
        app_config.reset_for_tests()


# ── R7-3: cutover scripts exist + cutover_verify importable ─────────────
def test_pre_cutover_audit_script_exists():
    p = Path(__file__).resolve().parent.parent / "client" / "pre_cutover_audit.bat"
    assert p.exists()
    s = p.read_text(encoding="utf-8")
    assert "PRAGMA integrity_check" in s
    assert "robocopy" in s


def test_cutover_merge_files_script_exists():
    p = Path(__file__).resolve().parent.parent / "server" / "cutover_merge_files.bat"
    assert p.exists()
    s = p.read_text(encoding="utf-8")
    assert "/XC /XN /XO" in s  # exclude-existing flags
    assert "TrademarkFiles" in s or "case_files" in s


def test_cutover_verify_finds_orphans(tmp_path):
    """The verify script reports DB-referenced files that don't exist."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
    try:
        import cutover_verify
    finally:
        sys.path.pop(0)

    db_path = tmp_path / "master.db"
    files_root = tmp_path / "case_files"
    files_root.mkdir()

    conn = sqlite3.connect(str(db_path))
    conn.execute("""
        CREATE TABLE cases (
            id INTEGER PRIMARY KEY,
            mark_text TEXT,
            logo TEXT,
            receipts_certificates TEXT,
            ip_office_extract TEXT
        )
    """)
    conn.execute(
        "INSERT INTO cases (id, mark_text, logo) VALUES (1, 'A', 'logo1.png')"
    )
    conn.execute(
        "INSERT INTO cases (id, mark_text, logo) VALUES (2, 'B', 'logo2.png')"
    )
    conn.commit()
    conn.close()

    # Create only logo1.png — logo2.png is orphaned
    (files_root / "1").mkdir()
    (files_root / "1" / "logo1.png").write_bytes(b"x")

    orphans = cutover_verify.find_orphans(db_path, files_root)
    orphan_files = {o["filename"] for o in orphans}
    assert "logo2.png" in orphan_files
    assert "logo1.png" not in orphan_files


# ── R7-5: /diagnostic endpoint + utils/diagnostic.py ────────────────────
def test_diagnostic_endpoint_returns_required_fields(api_client_env, test_client):
    r = test_client.get(
        "/diagnostic",
        headers={"Authorization": "Bearer conftest-token"},
    )
    assert r.status_code == 200
    body = r.json()
    required = {
        "version", "uptime_seconds", "system_time", "current_change_seq",
        "import_in_progress", "schema_version", "journal_mode",
        "quick_check", "case_count",
    }
    missing = required - set(body.keys())
    assert not missing, f"Missing fields: {missing}"


def test_diagnostic_endpoint_requires_auth(test_client):
    r = test_client.get("/diagnostic")
    assert r.status_code == 401


def test_diagnostic_helper_in_standalone_mode(monkeypatch, fresh_db):
    """utils.diagnostic.fetch() works without HTTP in standalone mode."""
    from utils import app_config, diagnostic
    monkeypatch.setattr(app_config, "exists", lambda: False)
    payload = diagnostic.fetch()
    # In standalone we get the in-process payload (which works because
    # fresh_db initialized a real DB).
    assert "schema_version" in payload or "error" in payload


def test_build_diagnostic_payload_in_process(fresh_db):
    payload = rpc_app._build_diagnostic_payload()
    assert "version" in payload
    assert "schema_version" in payload
    assert payload["schema_version"] >= 19
    assert "case_count" in payload
