"""Step 42 / R4-8: history_log.ip_address column + current_ip ContextVar."""

import pytest

from modules import database, history_db
from utils.setting_keys import ChangeType


@pytest.fixture
def db(tmp_path):
    db_path = tmp_path / "ip.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)
    conn = database.get_connection()
    conn.execute("INSERT INTO cases (mark_text, version) VALUES ('A', 1)")
    conn.commit()
    yield db_path
    database.close_all()


def _last_row(conn):
    return conn.execute(
        "SELECT changed_by, ip_address FROM history_log "
        "ORDER BY id DESC LIMIT 1"
    ).fetchone()


def test_v19_added_ip_address_column(db):
    conn = database.get_connection()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(history_log)")]
    assert "ip_address" in cols


def test_log_writes_explicit_ip(db):
    history_db.log(1, "field", "old", "new", ChangeType.UPDATE,
                   changed_by="alice", ip_address="192.168.1.42")
    row = _last_row(database.get_connection())
    assert row["changed_by"] == "alice"
    assert row["ip_address"] == "192.168.1.42"


def test_log_uses_current_ip_contextvar(db):
    token_user = history_db.current_user.set("bob")
    token_ip = history_db.current_ip.set("10.0.0.5")
    try:
        history_db.log(1, "field", "old", "new", ChangeType.UPDATE)
    finally:
        history_db.current_user.reset(token_user)
        history_db.current_ip.reset(token_ip)
    row = _last_row(database.get_connection())
    assert row["changed_by"] == "bob"
    assert row["ip_address"] == "10.0.0.5"


def test_log_no_ip_when_unset(db):
    history_db.log(1, "field", "old", "new", ChangeType.UPDATE,
                   changed_by="charlie")
    row = _last_row(database.get_connection())
    assert row["changed_by"] == "charlie"
    assert row["ip_address"] is None
