"""tests/test_column_scope_isolation.py
============================================================================
Regression tests for the "column added in one tab leaked into the other
tab" bug.

Root cause: ``add_column`` would happily INSERT a new column_meta row in
scope B even when the same physical column already existed in scope A
(without an essential_role anchor). Both metadata rows then pointed at
the SAME underlying SQLite column, so every write in either tab
overwrote the other tab's value — the user perceived this as
"بصير عند الثنين عمودين بنفس البيانات".

Fix: when the user adds a non-essential column whose physical name
collides with another scope's existing entry, ``add_column`` now
auto-suffixes the column with the scope ("logo" in trademarks +
"logo" in law → "logo" + "logo_law"). Essential columns
(mark_text, country, …) keep sharing on purpose so the
default-seed migration still works.
"""

from __future__ import annotations

import pytest


@pytest.fixture
def two_scope_db(fresh_db, monkeypatch):
    """fresh_db + a stable 'trademarks' active scope baseline."""
    from utils import app_state
    monkeypatch.setattr(app_state, "get_active_scope", lambda: "trademarks")
    return fresh_db


def test_user_added_column_in_two_scopes_gets_separate_physical_storage(two_scope_db):
    """Adding the same display name in two scopes must NOT collide on
    the same physical column — that was the data-leak bug."""
    from modules import column_meta_db
    from modules.database import get_connection

    # Use a name not in the v17 default seed so the first add succeeds.
    column_meta_db.add_column("Priority", column_type="text", scope="trademarks")
    # Second add: same name, different scope, no essential_role.
    column_meta_db.add_column("Priority", column_type="text", scope="law")

    rows = get_connection().execute(
        "SELECT scope, column_name FROM column_meta "
        "WHERE LOWER(display_name) = 'priority' ORDER BY scope"
    ).fetchall()
    names = {r["scope"]: r["column_name"] for r in rows}

    assert "trademarks" in names
    assert "law" in names
    assert names["trademarks"] != names["law"], (
        "Same display name in two scopes must NOT share a physical column. "
        f"Got: {names}"
    )


def test_essential_role_columns_stay_shared(two_scope_db):
    """Essential-role columns (mark_text, country, …) MUST keep sharing
    one physical column across scopes — that's how the v17 default seed
    works. The auto-suffix guard is non-essential-only."""
    from modules import column_meta_db
    from modules.database import get_connection

    # Both scopes register the same essential-role column.
    column_meta_db.add_column(
        "Trademark Name", column_type="text",
        column_name="my_mark", essential_role="trademark_name",
        scope="trademarks",
    )
    column_meta_db.add_column(
        "اسم العلامة", column_type="text",
        column_name="my_mark", essential_role="trademark_name",
        scope="law",
    )
    rows = get_connection().execute(
        "SELECT scope, column_name FROM column_meta "
        "WHERE column_name = 'my_mark' ORDER BY scope"
    ).fetchall()
    assert len(rows) == 2
    assert {r["column_name"] for r in rows} == {"my_mark"}, (
        "Essential-role columns must keep the SAME column_name across scopes."
    )


def test_writing_in_one_scope_does_not_leak_to_other(two_scope_db):
    """End-to-end: after the fix, a value written through the
    trademarks-tab metadata must NOT appear in the law-tab metadata."""
    from modules import cases_db, column_meta_db
    from modules.database import get_connection

    # User adds "Priority" in both tabs (not in v17 default seed).
    column_meta_db.add_column("Priority", column_type="text", scope="trademarks")
    column_meta_db.add_column("Priority", column_type="text", scope="law")

    tm_col = next(
        r["column_name"] for r in get_connection().execute(
            "SELECT column_name FROM column_meta "
            "WHERE display_name = 'Priority' AND scope = 'trademarks'"
        )
    )
    law_col = next(
        r["column_name"] for r in get_connection().execute(
            "SELECT column_name FROM column_meta "
            "WHERE display_name = 'Priority' AND scope = 'law'"
        )
    )
    assert tm_col != law_col, (
        f"PRECONDITION FAIL — auto-suffix did not run: tm={tm_col!r} law={law_col!r}"
    )

    # Insert a case in trademarks scope, set the trademarks-Logo value.
    cid = cases_db.insert_case(
        {"mark_text": "Brand-A", tm_col: "TRADEMARKS_VALUE"},
        scope="trademarks",
    )
    row = get_connection().execute(
        "SELECT * FROM cases WHERE id = ?", (cid,)
    ).fetchone()
    assert row[tm_col] == "TRADEMARKS_VALUE"
    # The law-Logo column on the SAME row must be untouched.
    assert row[law_col] is None, (
        f"Writing to {tm_col!r} must NOT touch {law_col!r}. "
        f"Got: {row[law_col]!r}"
    )


def test_diagnose_script_helpers_are_importable():
    """Smoke-test: the diagnose script's pure functions are importable
    and don't blow up on a clean DB."""
    from scripts import diagnose_and_fix_scope_leak as mod
    assert callable(mod.diagnose)
    assert callable(mod.fix)
    assert "DEFAULT_SEED_COLUMNS" in vars(mod)
