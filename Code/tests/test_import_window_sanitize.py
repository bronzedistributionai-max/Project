"""Regression tests for client-local column-name sanitization in import UI."""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from modules import column_meta_db
from ui.redesign.import_window import ImportWindow
from utils.column_names import sanitize_column_name


PROJECT_ROOT = Path(__file__).resolve().parents[1]
_APP = QApplication.instance() or QApplication(sys.argv)


def test_shared_sanitize_helper_matches_column_meta_alias():
    """The shared helper and column_meta_db alias must stay behaviorally identical."""
    samples = [
        "Trademark Name",
        "  123 Country / Region  ",
        "!!!",
        "Owner__Name",
        "Deadline / Expiry Date",
    ]

    for sample in samples:
        assert sanitize_column_name(sample) == column_meta_db.sanitize_column_name(sample)


def test_import_window_source_no_longer_calls_column_meta_db_sanitize():
    """Client-mode import UI must not route pure sanitization through RPC."""
    src = (PROJECT_ROOT / "ui" / "redesign" / "import_window.py").read_text(
        encoding="utf-8"
    )
    assert "column_meta_db.sanitize_column_name" not in src
    assert "from utils.column_names import sanitize_column_name" in src


def test_auto_detect_roles_uses_local_sanitize_helper(monkeypatch):
    """The auto-detect path should keep working even if the proxied alias explodes."""
    win = ImportWindow()
    try:
        win._headers = ["Country", "Trademark", "Deadline"]
        monkeypatch.setattr(
            column_meta_db,
            "get_essential_mapping",
            lambda *args, **kwargs: {"country": "country"},
        )

        def _boom(*_args, **_kwargs):
            raise AssertionError("proxy-bound sanitize helper should not be called")

        monkeypatch.setattr(column_meta_db, "sanitize_column_name", _boom)

        detected = win._auto_detect_roles()

        assert detected["country"] == "Country"
        assert detected["trademark_name"] == "Trademark"
        assert detected["deadline"] == "Deadline"
    finally:
        win.close()
        win.deleteLater()
