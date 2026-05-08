"""F-010 (audit fix): post-timeout recovery probes are bounded.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
``stage_for_upload``'s except branch reads ``_path_exists(unc_dir)``,
``_path_exists(marker_unc)``, and emits a diagnostic warning that
calls ``_path_exists`` two more times. Pre-fix none of those calls
were wrapped in ``_run_with_timeout`` — so when the OUTER
``UNCOperationTimeout`` had just fired (the share is hung), each
recovery probe re-entered the SMB redirector and blocked for the
OS-level SMB timeout (Windows defaults 30-45 s; up to 60 s+ with
LanmanWorkstation\\Parameters\\SessTimeout). The configurable 10 s
``staging_promote_timeout_seconds`` budget became decorative — total
wall-clock on a hung share could reach 90+ seconds.

Post-fix invariant: every recovery probe goes through
``_path_exists_bounded`` which wraps ``_path_exists`` in
``_run_with_timeout(timeout=_RECOVERY_PROBE_TIMEOUT_SECONDS)``. A
hard timeout in the bounded helper returns False (treated as "not
promoted"); UNCAuthenticationError still bubbles out unchanged so
the existing F-9 auth-pass-through test keeps passing.
"""

from __future__ import annotations

import time

import pytest


def test_F010_path_exists_bounded_returns_false_on_timeout(monkeypatch):
    """The bounded helper MUST swallow UNCOperationTimeout and return
    False — otherwise the recovery branch above gets the same OS-level
    block the audit captured."""
    from utils import upload_staging as us

    def _slow_stat(path, *, auth_path=None):
        # Simulate a hung SMB stat() that takes 5 s — far beyond the
        # 1 s recovery budget. The bounded helper should fire its
        # own UNCOperationTimeout long before this returns.
        time.sleep(5.0)
        return True

    monkeypatch.setattr(us, "_path_exists", _slow_stat)

    t0 = time.monotonic()
    result = us._path_exists_bounded(
        "\\\\unreachable\\share\\dir",
        timeout=0.2,
        label="f010-test",
    )
    elapsed = time.monotonic() - t0

    assert result is False, (
        "F-010 REGRESSION: bounded helper did not swallow the "
        "UNCOperationTimeout — caller would propagate it instead of "
        "treating the probe as 'not promoted'."
    )
    assert elapsed < 1.5, (
        f"F-010 REGRESSION: bounded helper took {elapsed:.2f}s — the "
        f"0.2s budget was not enforced; the SMB redirector is being "
        f"re-entered without bound."
    )


def test_F010_path_exists_bounded_propagates_auth_error(monkeypatch):
    """UNCAuthenticationError MUST bubble out unchanged so the
    existing auth-pass-through tests
    (test_stage_for_upload_timeout_path_preserves_unc_auth_root_cause)
    keep working — only UNCOperationTimeout is swallowed."""
    from utils import upload_staging as us

    def _auth_failing_stat(path, *, auth_path=None):
        raise us.UNCAuthenticationError("synthetic auth failure")

    monkeypatch.setattr(us, "_path_exists", _auth_failing_stat)

    with pytest.raises(us.UNCAuthenticationError, match="synthetic"):
        us._path_exists_bounded(
            "\\\\srv\\share",
            timeout=1.0,
            label="f010-auth",
        )


def test_F010_path_exists_bounded_returns_true_on_success(monkeypatch):
    """Sanity: the happy path still returns True so the recovery
    branch's "is unc_dir present?" question is answered correctly
    when the share IS reachable."""
    from utils import upload_staging as us

    monkeypatch.setattr(
        us, "_path_exists", lambda path, *, auth_path=None: True,
    )
    assert us._path_exists_bounded(
        "\\\\srv\\share", timeout=1.0, label="f010-happy",
    ) is True


def test_F010_recovery_branch_uses_bounded_helper_at_all_three_sites():
    """Source-level guard: every recovery-branch _path_exists call
    must go through the bounded variant. A future refactor that
    reverts to the unbounded form re-opens the OS-level wait."""
    from pathlib import Path
    src = (
        Path(__file__).resolve().parent.parent
        / "utils" / "upload_staging.py"
    ).read_text(encoding="utf-8")

    # Find the stage_for_upload body.
    idx = src.find("def stage_for_upload(")
    assert idx != -1
    body = src[idx: idx + 30000]

    # The recovery branch sits inside the `except Exception as _outer_exc:`
    # handler. Slice that region to scope the search.
    rec_start = body.find("except Exception as _outer_exc:")
    assert rec_start != -1, "could not locate recovery branch in stage_for_upload"
    rec_end = body.find("# hardening Phase 5A.2", rec_start)
    if rec_end == -1:
        rec_end = rec_start + 8000  # generous fallback
    recovery = body[rec_start:rec_end]

    # The recovery branch must not contain ANY raw _path_exists(...)
    # calls — every probe must use _path_exists_bounded.
    import re
    raw_calls = re.findall(r"\b_path_exists\(", recovery)
    bounded_calls = re.findall(r"\b_path_exists_bounded\(", recovery)

    assert not raw_calls, (
        f"F-010 REGRESSION: the recovery branch still contains "
        f"unbounded _path_exists(...) calls ({len(raw_calls)} found). "
        f"Every probe in this branch must go through "
        f"_path_exists_bounded so a hung SMB share cannot block the "
        f"recovery for the OS-level timeout."
    )
    assert len(bounded_calls) >= 3, (
        f"F-010 REGRESSION: expected at least 3 _path_exists_bounded "
        f"calls in the recovery branch (the audit identified 3 distinct "
        f"sites); found {len(bounded_calls)}."
    )
