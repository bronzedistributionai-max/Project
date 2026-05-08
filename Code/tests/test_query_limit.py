"""Step 34 / R3-3: query limit on cases_db.get_filtered + get_all_with_status
and api_client default injection."""

import pytest

from modules import api_client, cases_db, database
from utils import app_config


@pytest.fixture
def db(tmp_path):
    db_path = tmp_path / "limit.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)
    conn = database.get_connection()
    for i in range(10):
        conn.execute(
            "INSERT INTO cases (mark_text, version) VALUES (?, 1)",
            (f"M{i}",),
        )
    conn.commit()
    yield db_path
    database.close_all()


def test_get_filtered_limit_truncates(db):
    rows = cases_db.get_filtered({}, scope="trademarks", limit=3)
    assert len(rows) == 3


def test_get_filtered_no_limit_returns_all(db):
    rows = cases_db.get_filtered({}, scope="trademarks")
    assert len(rows) == 10


def test_get_all_with_status_limit_truncates(db):
    rows = cases_db.get_all_with_status(scope="trademarks", limit=4)
    assert len(rows) == 4


def test_get_all_with_status_star_scope_limit(db):
    rows = cases_db.get_all_with_status(scope="*", limit=2)
    assert len(rows) == 2


def test_paginated_reads_set_includes_both_functions():
    assert "cases_db.get_filtered" in api_client.PAGINATED_READS
    assert "cases_db.get_all_with_status" in api_client.PAGINATED_READS


def test_proxy_inject_default_limit(monkeypatch):
    """The api_client helper injects default_query_limit when none provided."""
    app_config.set_for_tests({
        "role": "client", "version": "1.0.0",
        "default_query_limit": 1234,
        "server_host": "x", "server_port": 1, "token": "x" * 16,
        "files_root_unc": r"\\x", "staging_unc": r"\\y", "staging_local": "C:/z",
    })
    try:
        kwargs = {}
        api_client._maybe_inject_query_limit("cases_db.get_filtered", kwargs)
        assert kwargs["limit"] == 1234
    finally:
        app_config.reset_for_tests()


def test_proxy_explicit_limit_wins(monkeypatch):
    app_config.set_for_tests({
        "role": "client", "version": "1.0.0",
        "default_query_limit": 1234,
        "server_host": "x", "server_port": 1, "token": "x" * 16,
        "files_root_unc": r"\\x", "staging_unc": r"\\y", "staging_local": "C:/z",
    })
    try:
        kwargs = {"limit": 50}
        api_client._maybe_inject_query_limit("cases_db.get_filtered", kwargs)
        assert kwargs["limit"] == 50
    finally:
        app_config.reset_for_tests()
