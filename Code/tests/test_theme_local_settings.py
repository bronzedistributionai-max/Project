"""Step 19: theme save/read goes through utils.local_settings (Component E)."""

from utils import local_settings


def test_save_and_read_theme(tmp_path, monkeypatch):
    monkeypatch.setattr(local_settings, "PATH", tmp_path / "local_settings.json")
    from ui import theme
    theme.save_theme("dark")
    assert local_settings.get("theme") == "dark"
    assert theme.get_saved_theme() == "dark"


def test_get_saved_theme_falls_back_to_default(tmp_path, monkeypatch):
    monkeypatch.setattr(local_settings, "PATH", tmp_path / "local_settings.json")
    from ui import theme
    # Empty file → default
    assert theme.get_saved_theme() in theme.AVAILABLE_THEMES
