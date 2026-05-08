"""Step 41 / R4-3: utils.messages catalog tests."""

import pytest

from utils import messages


def test_all_keys_resolve_to_strings():
    for key in messages.all_keys():
        v = messages.msg(key)
        assert isinstance(v, str) and v


def test_unknown_key_returns_key():
    assert messages.msg("totally_unknown_key") == "totally_unknown_key"


def test_format_substitution_works():
    out = messages.msg("rpc_version_mismatch", client="1.0.0", server="1.0.1")
    assert "1.0.0" in out and "1.0.1" in out


def test_format_missing_kwarg_does_not_crash():
    out = messages.msg("rpc_version_mismatch")  # no kwargs
    assert isinstance(out, str)
    assert "{client}" in out  # template returned unchanged on missing kwargs


def test_critical_keys_present():
    """The error catalog must cover the visible RPC failure modes."""
    required = {
        "rpc_unreachable", "rpc_timeout", "rpc_auth_failed",
        "rpc_version_mismatch", "occ_conflict",
        "occ_conflict_after_network_error", "record_deleted",
        "import_in_progress", "concurrent_import_rejected",
        "invalid_role", "config_missing_field",
    }
    have = set(messages.all_keys())
    missing = required - have
    assert not missing, f"Missing message keys: {missing}"


def test_has_key():
    assert messages.has_key("occ_conflict") is True
    assert messages.has_key("xxx_made_up") is False
