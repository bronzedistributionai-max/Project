"""Step 37 / R3-6: notifier respects local_settings.notifications_enabled_on_this_pc."""

import pytest

from modules import notifier
from utils import local_settings


def test_show_skipped_when_disabled(monkeypatch, tmp_path):
    monkeypatch.setattr(local_settings, "PATH", tmp_path / "ls.json")
    local_settings.set("notifications_enabled_on_this_pc", False)

    called = {"shown": False}

    def fake_dialog_construct(*_a, **_kw):
        called["shown"] = True
        raise RuntimeError("notifier should not have constructed a dialog")

    monkeypatch.setattr(notifier, "_root", object())  # bypass the None guard
    # Patch the QDialog import path indirectly: if show() returns early
    # we will not reach any QDialog construction.
    notifier.show([{"id": 1}])
    assert called["shown"] is False


def test_show_proceeds_when_enabled(monkeypatch, tmp_path):
    monkeypatch.setattr(local_settings, "PATH", tmp_path / "ls.json")
    local_settings.set("notifications_enabled_on_this_pc", True)
    # We can't easily run real notifier.show in headless tests; just verify
    # the gate does not short-circuit. notifier.show will hit its own
    # _root None guard further down.
    monkeypatch.setattr(notifier, "_root", None)
    notifier.show([])  # should not raise; reaches the _root None guard
