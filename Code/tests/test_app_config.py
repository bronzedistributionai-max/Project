"""Tests for utils.app_config — config loader & role validation (Step 1)."""

import json

import pytest

from utils import app_config


@pytest.fixture(autouse=True)
def _reset():
    app_config.reset_for_tests()
    yield
    app_config.reset_for_tests()


def _write(tmp_path, data):
    p = tmp_path / "app_config.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_load_standalone_minimal(tmp_path):
    p = _write(tmp_path, {"role": "standalone", "version": "1.0.0"})
    cfg = app_config.load(p)
    assert cfg["role"] == "standalone"
    # defaults are merged
    assert cfg["default_query_limit"] == 2000
    assert cfg["backup_retention_count"] == 30


def test_load_server_full(tmp_path):
    p = _write(tmp_path, {
        "role": "server", "version": "1.0.0",
        "bind_host": "0.0.0.0", "bind_port": 8765, "token": "x" * 32,
        "files_root_local": "C:/x", "files_root_unc": r"\\srv\TMFiles\case_files",
        "staging_local": "C:/x/_staging", "staging_unc": r"\\srv\TMFiles\_staging",
    })
    cfg = app_config.load(p)
    assert cfg["bind_port"] == 8765


def test_load_client_full(tmp_path):
    p = _write(tmp_path, {
        "role": "client", "version": "1.0.0",
        "server_host": "192.168.1.10", "server_port": 8765, "token": "x" * 32,
        "files_root_unc": r"\\srv\TMFiles\case_files",
        "staging_unc": r"\\srv\TMFiles\_staging",
        "staging_local": "C:/x/_staging",
    })
    cfg = app_config.load(p)
    assert cfg["role"] == "client"


def test_invalid_role_raises(tmp_path):
    p = _write(tmp_path, {"role": "cleint", "version": "1.0.0"})
    with pytest.raises(app_config.ConfigError, match="Invalid role"):
        app_config.load(p)


def test_missing_required_field_raises(tmp_path):
    p = _write(tmp_path, {"role": "server", "version": "1.0.0"})
    with pytest.raises(app_config.ConfigError, match="Missing required fields"):
        app_config.load(p)


def test_missing_file_raises(tmp_path):
    with pytest.raises(app_config.ConfigError, match="not found"):
        app_config.load(tmp_path / "nope.json")


def test_malformed_json_raises(tmp_path):
    p = tmp_path / "app_config.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(app_config.ConfigError, match="Malformed JSON"):
        app_config.load(p)


def test_app_version_constant():
    assert isinstance(app_config.APP_VERSION, str)
    assert len(app_config.APP_VERSION) >= 5  # e.g. "1.0.0"


def test_set_for_tests_and_get():
    app_config.set_for_tests({
        "role": "client", "version": "1.0.0",
        "staging_unc": r"\\srv\stg", "staging_local": "C:/stg",
    })
    assert app_config.role() == "client"
    assert app_config.get_staging_paths() == (r"\\srv\stg", "C:/stg")
