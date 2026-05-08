"""F-005 (audit fix): required path-shape fields must be non-empty.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
Pre-fix, ``app_config.load`` only checked that required keys were
PRESENT in the JSON object — an empty string passed the gate and was
merged into the runtime config. ``utils/files_root.get`` then took
``Path("")`` (which Python on Windows resolves to the current working
directory) and handed it to every attachment / staging consumer.

Concrete failure: a server config with ``"files_root_local": ""``
silently rerouted every attachment write to the directory the
process was launched from. DB rows then pointed at files outside the
intended share root. The application logged no warning because every
``Path.exists()`` / ``mkdir`` succeeded — the wrong place was a
perfectly valid directory.

Post-fix invariants:
  * ``app_config.load`` raises ``ConfigError`` for empty / whitespace
    path-typed fields (per role).
  * ``utils/files_root.get`` performs the same check before returning
    a path so a runtime bypass (``set_for_tests``, a future default
    change) cannot silently fall through to CWD either.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from utils import app_config


def _write_config(path: Path, role: str, **overrides) -> Path:
    """Build a minimal valid config of ``role`` then apply overrides.

    All overrides win; pass ``files_root_local=""`` to exercise the
    empty-path gate.
    """
    base: dict = {
        "role": role,
        "version": "1.0",
        "token": "x" * 64,
    }
    if role == "server":
        base.update({
            "bind_host": "0.0.0.0",
            "bind_port": 8765,
            "files_root_local": r"C:\TrademarkFiles\case_files",
            "files_root_unc": r"\\HOST\TMFiles\case_files",
            "staging_local": r"C:\TrademarkFiles\_staging",
            "staging_unc": r"\\HOST\TMFiles\_staging",
        })
    elif role == "client":
        base.update({
            "server_host": "10.0.0.5",
            "server_port": 8765,
            "files_root_unc": r"\\HOST\TMFiles\case_files",
            "staging_unc": r"\\HOST\TMFiles\_staging",
            "staging_local": r"C:\TrademarkFiles\_staging",
        })
    base.update(overrides)
    path.write_text(json.dumps(base), encoding="utf-8")
    return path


# ─────────────────────────────────────────────────────────────────────
# Server-role: every path field must be non-empty
# ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "field",
    [
        "files_root_local",
        "files_root_unc",
        "staging_local",
        "staging_unc",
    ],
)
def test_F005_server_config_rejects_empty_path_field(tmp_path, field):
    """Pre-fix: an empty path string slipped through and was merged
    into the runtime config. Post-fix: ConfigError with a message
    that names the offending field + the F-005 audit ID."""
    cfg_path = _write_config(tmp_path / "app_config.json", role="server",
                             **{field: ""})
    with pytest.raises(app_config.ConfigError, match=field):
        app_config.load(cfg_path)


@pytest.mark.parametrize(
    "field",
    [
        "files_root_local",
        "files_root_unc",
        "staging_local",
        "staging_unc",
    ],
)
def test_F005_server_config_rejects_whitespace_only_path_field(tmp_path, field):
    """Whitespace-only is the same shape as empty for filesystem semantics
    — Path("   ") still resolves to CWD. Must also be rejected."""
    cfg_path = _write_config(tmp_path / "app_config.json", role="server",
                             **{field: "   "})
    with pytest.raises(app_config.ConfigError, match=field):
        app_config.load(cfg_path)


def test_F005_server_config_accepts_valid_path_fields(tmp_path):
    """Sanity: a fully-populated server config still loads."""
    cfg_path = _write_config(tmp_path / "app_config.json", role="server")
    merged = app_config.load(cfg_path)
    assert merged["files_root_local"].strip()
    assert merged["files_root_unc"].strip()


# ─────────────────────────────────────────────────────────────────────
# Client-role: parallel coverage — empty UNC / staging paths blocked
# ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "field",
    [
        "server_host",
        "files_root_unc",
        "staging_unc",
        "staging_local",
    ],
)
def test_F005_client_config_rejects_empty_path_field(tmp_path, field):
    cfg_path = _write_config(tmp_path / "app_config.json", role="client",
                             **{field: ""})
    with pytest.raises(app_config.ConfigError, match=field):
        app_config.load(cfg_path)


# ─────────────────────────────────────────────────────────────────────
# files_root.get defence-in-depth — even if load is bypassed, a falsy
# value must not silently reroute to CWD.
# ─────────────────────────────────────────────────────────────────────


def test_F005_files_root_get_rejects_runtime_empty_files_root_local(monkeypatch):
    """Even if a runtime bypass mutates the merged config to empty,
    files_root.get MUST raise instead of returning Path("")."""
    from utils import files_root

    # Patch app_config to claim the role is 'server' but return an
    # empty files_root_local — same shape as the pre-fix bug.
    class _FakeAppConfig:
        ConfigError = app_config.ConfigError

        @staticmethod
        def exists():
            return True

        @staticmethod
        def role():
            return "server"

        @staticmethod
        def get(key, default=None):
            if key == "files_root_local":
                return ""
            return default

    # files_root.get() does ``from utils import app_config`` inside the
    # function body. Monkey-patch the symbols on the real module so the
    # in-function import sees the falsy value.
    monkeypatch.setattr(app_config, "exists", _FakeAppConfig.exists)
    monkeypatch.setattr(app_config, "role", _FakeAppConfig.role)
    monkeypatch.setattr(app_config, "get", _FakeAppConfig.get)

    with pytest.raises(app_config.ConfigError, match="files_root_local"):
        files_root.get()


def test_F005_files_root_get_rejects_runtime_whitespace_files_root_local(monkeypatch):
    from utils import files_root

    class _FakeAppConfig:
        ConfigError = app_config.ConfigError

        @staticmethod
        def exists():
            return True

        @staticmethod
        def role():
            return "server"

        @staticmethod
        def get(key, default=None):
            if key == "files_root_local":
                return "   "
            return default

    # files_root.get() does ``from utils import app_config`` inside the
    # function body. Monkey-patch the symbols on the real module so the
    # in-function import sees the falsy value.
    monkeypatch.setattr(app_config, "exists", _FakeAppConfig.exists)
    monkeypatch.setattr(app_config, "role", _FakeAppConfig.role)
    monkeypatch.setattr(app_config, "get", _FakeAppConfig.get)

    with pytest.raises(app_config.ConfigError, match="files_root_local"):
        files_root.get()
