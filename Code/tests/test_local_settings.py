"""Tests for utils.local_settings."""

import json

from utils import local_settings


def test_defaults_when_no_file(tmp_path, monkeypatch):
    monkeypatch.setattr(local_settings, "PATH", tmp_path / "local_settings.json")
    assert local_settings.get("theme") == "light"
    assert local_settings.get("notifications_enabled_on_this_pc") is True
    assert local_settings.get("nonexistent", "fallback") == "fallback"


def test_set_and_read_back(tmp_path, monkeypatch):
    p = tmp_path / "local_settings.json"
    monkeypatch.setattr(local_settings, "PATH", p)
    local_settings.set("theme", "dark")
    local_settings.set("notifications_enabled_on_this_pc", False)
    assert local_settings.get("theme") == "dark"
    assert local_settings.get("notifications_enabled_on_this_pc") is False
    raw = json.loads(p.read_text(encoding="utf-8"))
    assert raw == {"theme": "dark", "notifications_enabled_on_this_pc": False}


def test_all_merges_defaults_and_file(tmp_path, monkeypatch):
    monkeypatch.setattr(local_settings, "PATH", tmp_path / "local_settings.json")
    local_settings.set("theme", "dark")
    merged = local_settings.all()
    assert merged["theme"] == "dark"
    assert merged["notifications_enabled_on_this_pc"] is True
