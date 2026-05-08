"""F-008 (audit fix): Sentry user.id uses a per-install salt.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
Pre-fix, ``utils.sentry_setup._hash_user`` defaulted the salt to a
public literal (``'trademarkmonitor-v1'``) whenever the
``TRADEM_SENTRY_SALT`` environment variable was unset — and no
audited code path ever set that variable. Every install produced
the same digest for the same username, so anyone with Sentry access
could correlate "Alice" across customers AND recompute the digest
offline for any candidate username.

Post-fix:
  * ``_resolve_user_salt`` returns the env var when set + sized; else
    it generates / reads a per-install salt from ``local_settings.json``
    (per-machine), 256 bits of entropy.
  * If neither path produces a usable salt, it returns None — and
    ``initialize`` skips ``sentry_sdk.set_user`` entirely. The legacy
    public-literal fallback is GONE.
"""

from __future__ import annotations

import importlib

import pytest

from utils import sentry_setup


@pytest.fixture
def isolated_local_settings(tmp_path, monkeypatch):
    """Point local_settings at a tmp file so the test cannot pollute
    the real per-machine config."""
    from utils import local_settings as ls

    monkeypatch.setattr(ls, "PATH", tmp_path / "local_settings.json")
    yield ls


@pytest.fixture(autouse=True)
def clear_env_salt(monkeypatch):
    """Default to "no env var" so the local_settings path runs unless
    a test explicitly opts in to the env-var branch."""
    monkeypatch.delenv("TRADEM_SENTRY_SALT", raising=False)


def test_F008_no_public_literal_salt_path_remains():
    """The pre-fix code path that defaulted to the public literal must
    be GONE. We check this via the AST so a docstring / comment
    referencing the old literal does not produce a false positive.

    Concretely: walk the AST, find any ``str`` constant whose value is
    the public literal, and verify NONE of them sit inside an
    ``ast.Call`` to ``os.environ.get`` (the exact pre-fix shape).
    """
    import ast
    from pathlib import Path
    src = (
        Path(__file__).resolve().parent.parent / "utils" / "sentry_setup.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(src)

    bad: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        # Match os.environ.get(..., 'trademarkmonitor-v1') exactly —
        # the pre-fix shape.
        f = node.func
        is_environ_get = (
            isinstance(f, ast.Attribute)
            and f.attr == "get"
            and isinstance(f.value, ast.Attribute)
            and f.value.attr == "environ"
        )
        if not is_environ_get:
            continue
        for arg in node.args:
            if (
                isinstance(arg, ast.Constant)
                and isinstance(arg.value, str)
                and arg.value == "trademarkmonitor-v1"
            ):
                bad.append((node.lineno, ast.unparse(node)))

    assert not bad, (
        f"F-008 REGRESSION: os.environ.get(..., 'trademarkmonitor-v1') "
        f"is still reachable as code: {bad}. Every install would once "
        f"again produce dictionary-recoverable user.id values."
    )


def test_F008_resolve_user_salt_uses_env_var_when_present(monkeypatch):
    monkeypatch.setenv("TRADEM_SENTRY_SALT", "x" * 32)
    salt = sentry_setup._resolve_user_salt()
    assert salt == "x" * 32


def test_F008_resolve_user_salt_rejects_short_env_var(monkeypatch, isolated_local_settings):
    """Ops typo guard: a short env var must not be honoured (it would
    be cryptographically equivalent to the public literal)."""
    monkeypatch.setenv("TRADEM_SENTRY_SALT", "tiny")
    salt = sentry_setup._resolve_user_salt()
    # Short env value is rejected; we fall through to local_settings,
    # which generates a fresh strong salt.
    assert salt is not None
    assert salt != "tiny"
    assert len(salt) >= 32


def test_F008_resolve_user_salt_generates_persistent_per_install_value(
    isolated_local_settings,
):
    """First call generates + persists; second call returns the same."""
    s1 = sentry_setup._resolve_user_salt()
    s2 = sentry_setup._resolve_user_salt()
    assert s1 is not None
    assert s1 == s2, (
        "F-008 REGRESSION: the per-install salt is not stable across "
        "calls. user.id values would change every launch — operationally "
        "useless for support correlation."
    )
    # And the salt was persisted under the documented key.
    assert isolated_local_settings.get(
        sentry_setup._SENTRY_SALT_LOCAL_SETTING_KEY,
    ) == s1


def test_F008_per_install_salts_differ_across_machines(tmp_path, monkeypatch):
    """Two separate local_settings files (i.e. two installs) must
    yield two different salts — that is the entire point of the fix."""
    from utils import local_settings as ls

    monkeypatch.setattr(ls, "PATH", tmp_path / "install_a.json")
    salt_a = sentry_setup._resolve_user_salt()

    monkeypatch.setattr(ls, "PATH", tmp_path / "install_b.json")
    salt_b = sentry_setup._resolve_user_salt()

    assert salt_a != salt_b, (
        "F-008 REGRESSION: two installs share the same salt. user.id "
        "values are correlatable across deployments again."
    )


def test_F008_hash_user_returns_none_when_no_salt_available(monkeypatch, tmp_path):
    """If both env var and local_settings persist FAIL, _hash_user
    returns None and the caller MUST skip set_user. Exercises the
    final fail-closed branch."""
    from utils import local_settings as ls

    # Make local_settings unwritable / unreadable.
    def _broken_get(*a, **kw):
        raise RuntimeError("simulated local_settings read failure")
    def _broken_set(*a, **kw):
        raise RuntimeError("simulated local_settings write failure")
    monkeypatch.setattr(ls, "get", _broken_get)
    monkeypatch.setattr(ls, "set", _broken_set)

    assert sentry_setup._hash_user("alice") is None, (
        "F-008 REGRESSION: with no salt source available, _hash_user "
        "returned a non-None value — that means a public-salt or "
        "fixed-fallback path is still reachable and the audit fix "
        "is incomplete."
    )


def test_F008_hash_user_returns_stable_digest_with_salt(isolated_local_settings):
    """Sanity: with a salt, the digest is deterministic + 16 hex chars."""
    h1 = sentry_setup._hash_user("alice")
    h2 = sentry_setup._hash_user("alice")
    assert h1 == h2
    assert h1 is not None
    assert len(h1) == 16
    # And different users get different hashes.
    assert sentry_setup._hash_user("bob") != h1
