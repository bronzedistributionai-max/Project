"""Tests for the history_db.current_user ContextVar default (Step 4 / A.2).

Verifies that log() and log_batch_delete() fall back to current_user.get()
when the caller does not pass an explicit changed_by, and that an explicit
value still overrides the contextvar.
"""

import pytest

from modules import database, history_db, settings_db
from utils.setting_keys import ChangeType


@pytest.fixture
def tmp_db(tmp_path):
    db_path = tmp_path / "test.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)
    conn = database.get_connection()
    conn.execute(
        "INSERT INTO cases (mark_text, version) VALUES (?, ?)",
        ("ACME", 1),
    )
    conn.commit()
    yield db_path
    database.close_all()


def _last_changed_by(case_id: int = 1) -> str:
    conn = database.get_connection()
    row = conn.execute(
        "SELECT changed_by FROM history_log WHERE case_id=? "
        "ORDER BY id DESC LIMIT 1",
        (case_id,),
    ).fetchone()
    return row["changed_by"] if row else None


def test_default_user_when_no_contextvar(tmp_db):
    history_db.log(1, "field", "old", "new", ChangeType.UPDATE)
    assert _last_changed_by() == "User"


def test_contextvar_used_when_set(tmp_db):
    token = history_db.current_user.set("alice")
    try:
        history_db.log(1, "field", "old", "new", ChangeType.UPDATE)
        assert _last_changed_by() == "alice"
    finally:
        history_db.current_user.reset(token)


def test_explicit_changed_by_overrides_contextvar(tmp_db):
    token = history_db.current_user.set("alice")
    try:
        history_db.log(1, "field", "old", "new", ChangeType.UPDATE, changed_by="bob")
        assert _last_changed_by() == "bob"
    finally:
        history_db.current_user.reset(token)


def test_log_batch_delete_uses_contextvar(tmp_db):
    token = history_db.current_user.set("carol")
    try:
        history_db.log_batch_delete([{"id": 1, "mark_text": "ACME"}])
        assert _last_changed_by() == "carol"
    finally:
        history_db.current_user.reset(token)


def test_log_batch_delete_explicit_overrides(tmp_db):
    token = history_db.current_user.set("carol")
    try:
        history_db.log_batch_delete(
            [{"id": 1, "mark_text": "ACME"}], changed_by="dave"
        )
        assert _last_changed_by() == "dave"
    finally:
        history_db.current_user.reset(token)
