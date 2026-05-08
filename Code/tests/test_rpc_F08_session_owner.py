"""tests/test_rpc_F08_session_owner.py
============================================================================
F-08 (P4 Day 1, 2026-04-19) regression tests for the session-ownership
hijack fix.

Pre-fix scenario:
  * ``_extract_caller_user(None)`` returned ``"User"`` (a string).
  * ``_new_session()`` defaulted ``owner="User"``.
  * ``_check_session_owner`` accepted ANY caller when ``owner == "User"``.
  → Any two clients on the same shared bearer token who BOTH omitted the
    X-Caller-User header could hijack each other's import sessions:
      * Read each other's progress (information disclosure).
      * Cancel each other's imports (denial of service).
      * Submit writes under the victim's session (data corruption).

Post-fix:
  * ``_extract_session_owner`` returns ``None`` for missing / garbage
    headers (distinct from the legitimate ``"User"`` string).
  * ``_new_session`` defaults to ``owner=None``.
  * ``_check_session_owner`` allows ``owner is None`` (legacy / anon)
    with a logged audit trail; otherwise enforces strict equality.

P4 policy compliance:
  * Rule 1 (disappearing request): F-08 is auth, NOT request lifecycle —
    no requests disappear. N/A.
  * Rule 2 (except: pass): the 2 pre-existing patterns at rpc_app.py:1198
    + 1206 were converted to justified comments in the same commit.
  * Rule 3 (mock-based): direct call on rpc_app helpers (no real server).
  * Rule 4 (untestable scenarios): full multi-client race needs distributed
    harness — covered by contract test on the helper functions instead.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from server import rpc_app


# ── Helper unit tests — _extract_session_owner ───────────────────────────
def test_F08_session_owner_None_for_missing_header():
    """Missing X-Caller-User → owner=None (no owner recorded).
    Pre-fix: returned "User" → silent hijack vector."""
    assert rpc_app._extract_session_owner(None) is None
    assert rpc_app._extract_session_owner("") is None


def test_F08_session_owner_None_for_garbage_header():
    """Control-character-only / decode-failed headers → owner=None.
    These would have decoded to the dummy "User" pre-fix and triggered
    the hijack branch."""
    # Control-only header — sanitiser substitutes "?" then falls back
    # to "User" because the cleaned value is empty.
    assert rpc_app._extract_session_owner("\x00\x01\x02") is None


def test_F08_session_owner_preserved_for_legitimate_user_named_User():
    """Edge case: a real user named "User" / "user" (any case) MUST
    keep their identity. The fix MUST NOT silently drop a legitimate
    owner string. The case-insensitive raw match in
    ``_extract_session_owner`` distinguishes "user really typed
    'User' / 'user'" from "sanitiser fell back to dummy 'User'"."""
    assert rpc_app._extract_session_owner("User") == "User"
    # Lowercase preserved through ``_extract_caller_user`` (no case norm).
    assert rpc_app._extract_session_owner("user") == "user"


def test_F08_session_owner_preserved_for_normal_users():
    """Realistic identities flow through unchanged."""
    assert rpc_app._extract_session_owner("alice") == "alice"
    assert rpc_app._extract_session_owner("bob.smith") == "bob.smith"


# ── Helper unit tests — _new_session default ─────────────────────────────
def test_F08_new_session_default_owner_is_anon_pseudo_id():
    """Patch A (2026-04-19): default owner is ``anon:<hex>``, NOT None.
    Pre-Patch-A: all anonymous sessions stored owner=None — accidental
    cross-access between distinct anonymous sessions appeared as
    indistinguishable log lines. Post-Patch-A: each session gets a
    unique correlation ID."""
    sid_a = rpc_app._new_session()
    sid_b = rpc_app._new_session()
    try:
        owner_a = rpc_app._import_sessions[sid_a]['owner']
        owner_b = rpc_app._import_sessions[sid_b]['owner']
        assert owner_a is not None
        assert owner_b is not None
        assert owner_a.startswith('anon:'), (
            f'Patch A regressed: anon owner format changed. Got {owner_a!r}'
        )
        assert owner_b.startswith('anon:')
        assert owner_a != owner_b, (
            f'Patch A regressed: two distinct anonymous sessions got the '
            f'SAME pseudo-owner {owner_a!r}. Correlation broken — log '
            f'analysis cannot distinguish anon-pool A from anon-pool B.'
        )
    finally:
        rpc_app._import_sessions.pop(sid_a, None)
        rpc_app._import_sessions.pop(sid_b, None)


# ── _check_session_owner — the actual auth gate ──────────────────────────
def test_F08_check_owner_anon_pseudo_id_allows_any_caller_with_log(caplog):
    """Patch A: anonymous sessions (owner starts with ``anon:``) allow
    any caller — but the log MUST include the correlation pseudo-owner
    so post-mortem analysis can tie cross-anon accesses together."""
    import logging
    sess = {'owner': 'anon:abc12345'}
    with caplog.at_level(logging.INFO):
        rpc_app._check_session_owner(sess, 'any-caller')
    info_msgs = [r.message for r in caplog.records if r.levelno == logging.INFO]
    assert any('F-08' in m for m in info_msgs), (
        f'F-08 regressed: anonymous session access was NOT logged. '
        f'Captured: {info_msgs}'
    )
    # The log must include the correlation pseudo-owner, not just "None".
    assert any('anon:abc12345' in m for m in info_msgs), (
        f'Patch A regressed: log does NOT carry the correlation ID. '
        f'Cross-anon access becomes untraceable. Captured: {info_msgs}'
    )


def test_F08_check_owner_None_still_works_as_defensive_backstop(caplog):
    """Defensive backstop: if some path bypasses ``_new_session`` and
    constructs a session with owner=None directly, the check should
    still treat it as anonymous (allow + log). Patch A documents this
    in ``_check_session_owner`` docstring."""
    import logging
    sess = {'owner': None}
    with caplog.at_level(logging.INFO):
        rpc_app._check_session_owner(sess, 'any-caller')
    info_msgs = [r.message for r in caplog.records if r.levelno == logging.INFO]
    assert any('F-08' in m for m in info_msgs)


def test_F08_check_owner_string_enforces_equality():
    """When owner is a real string, the caller MUST match exactly.
    Mismatch → 403 (HTTPException)."""
    sess = {'owner': 'alice'}
    # Same caller — allowed (no exception).
    rpc_app._check_session_owner(sess, 'alice')

    # Different caller — 403.
    with pytest.raises(HTTPException) as excinfo:
        rpc_app._check_session_owner(sess, 'bob')
    assert excinfo.value.status_code == 403


def test_F08_check_owner_legitimate_User_string_NOT_legacy_bypass():
    """The fix's CRITICAL guarantee: a session owned by a user
    legitimately named "User" must be ENFORCED — caller "alice" must
    NOT be able to hijack a "User"-owned session.

    Pre-fix: owner == "User" → unconditional pass. Post-fix: only
    ``owner is None`` triggers the bypass; the string "User" is just
    another caller name to enforce equality against.
    """
    sess = {'owner': 'User'}  # legitimate user named "User"

    # Same legitimate caller — allowed.
    rpc_app._check_session_owner(sess, 'User')

    # Different caller — 403 (the post-fix MUST reject this).
    with pytest.raises(HTTPException) as excinfo:
        rpc_app._check_session_owner(sess, 'alice')
    assert excinfo.value.status_code == 403, (
        'F-08 REGRESSED: a session legitimately owned by user "User" was '
        'hijacked by caller "alice". The legacy "User"-string-bypass is '
        'back. This is the EXACT attack vector F-08 documents.'
    )


# ── End-to-end policy compliance check ───────────────────────────────────
def test_F08_legacy_check_session_owner_string_User_does_NOT_bypass():
    """Bonus regression: even if some pre-fix in-memory session somehow
    survives a process restart with the literal string "User" as owner
    (which it shouldn't — sessions are in-memory only), the F-08 fix
    still enforces equality. Belt-and-braces: the hijack bypass is
    architecturally impossible after the fix."""
    sess = {'owner': 'User'}  # surviving pre-fix session
    with pytest.raises(HTTPException):
        rpc_app._check_session_owner(sess, 'attacker')


# ── Patch B (2026-04-19, post-second-review) — normalisation decoupling ──
def test_F08_patch_B_extract_session_owner_does_not_couple_on_User_literal():
    """Patch B: ``_extract_session_owner`` must NOT depend on
    ``_extract_caller_user`` returning the literal string ``"User"``
    as a fallback. A future change to that fallback would silently
    break F-08's session-ownership semantic.

    The new implementation does its own minimal sanitisation and
    returns ``None`` directly on any failure — no magic string
    coupling.
    """
    import inspect
    src = inspect.getsource(rpc_app._extract_session_owner)
    # Strip docstring (the rationale text legitimately mentions
    # _extract_caller_user — we want the EXECUTABLE code only).
    body = src.split('"""', 2)
    code_only = body[2] if len(body) >= 3 else src
    # The function must NOT CALL _extract_caller_user (the coupling
    # the second review flagged as a smell). Mentions in docstring OK.
    assert '_extract_caller_user(' not in code_only, (
        f'Patch B regressed: _extract_session_owner still calls '
        f'_extract_caller_user. The "User" literal coupling re-creates '
        f'the hidden special-case the second review flagged.\n'
        f'Code body:\n{code_only}'
    )
    # The function MUST return None (not "" or "User") for failure
    # modes — verify by source pattern + behaviour.
    assert 'return None' in code_only


def test_F08_patch_B_no_case_normalisation_inconsistency():
    """Patch B: case is preserved verbatim from the URL-decoded header.
    Pre-Patch-B test discovered "user" → "user" but documentation
    suggested "user" → "User". The ambiguity itself is the smell —
    Patch B locks the contract: case preserved, no normalisation."""
    # All-lowercase preserved.
    assert rpc_app._extract_session_owner("alice") == "alice"
    assert rpc_app._extract_session_owner("user") == "user"
    # Mixed-case preserved.
    assert rpc_app._extract_session_owner("Alice") == "Alice"
    assert rpc_app._extract_session_owner("UserAlice") == "UserAlice"
    # All-uppercase preserved.
    assert rpc_app._extract_session_owner("USER") == "USER"


def test_F08_patch_B_url_decode_still_works():
    """Patch B preserves the URL-decoding behaviour from the original
    ``_extract_caller_user`` (callers may legitimately percent-encode
    non-ASCII names)."""
    # %20 = space (legitimate username with space).
    assert rpc_app._extract_session_owner("alice%20smith") == "alice smith"


def test_F08_patch_B_returns_None_on_decode_failure():
    """Patch B: any decode / scrub failure → None (no fallback string)."""
    # Bare control chars — sanitiser substitutes '?' then refuses.
    assert rpc_app._extract_session_owner("\n\t\r") is None
