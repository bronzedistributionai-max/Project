"""F-009 (audit fix): auto-setup must verify the share's actual target path.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
Pre-fix, ``utils/server_setup.configure_server_machine`` treated any
``OK`` status from the elevated batch as authoritative success. The
batch's ``net share TMFiles`` re-check fired only when the initial
``net share TMFiles="<parent>"`` returned errorlevel 2 (the share
already exists). That re-check confirmed the share's NAME existed —
it did NOT verify the share's BACKING PATH matched the requested
``<parent>``. An older / manual ``TMFiles`` share bound to a
different folder still produced ``ok=True``; the wizard then wrote
``\\HOST\TMFiles\case_files`` UNC paths into ``app_config.json`` and
clients silently read/wrote attachments under the WRONG tree.

Post-fix invariant: after the batch returns OK, ``configure_server_machine``
queries the live share via WMIC (with PowerShell fallback) and
compares the actual ``Path`` field to the requested parent.
Mismatch → ``SetupResult(ok=False, ...)`` with a remediation
message. The wizard's green-banner success path NEVER fires for a
mismatched share again.
"""

from __future__ import annotations

from pathlib import Path

import pytest


def _read_server_setup_source() -> str:
    return (
        Path(__file__).resolve().parent.parent / "utils" / "server_setup.py"
    ).read_text(encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────
# Source-level guards — keep the verification step from being deleted.
# ─────────────────────────────────────────────────────────────────────


def test_F009_configure_calls_share_path_verifier():
    """``configure_server_machine`` must invoke a path-querying tool
    after the batch returns OK. Pre-fix it returned SetupResult(ok=True)
    immediately; this guard fails if a future refactor restores that
    behaviour."""
    src = _read_server_setup_source()
    assert "F-009" in src, (
        "F-009 REGRESSION: the audit ID anchor is missing from "
        "utils/server_setup.py. Either restore the comment or update "
        "this guard."
    )
    # The verifier uses one of: wmic / Get-SmbShare. Either is
    # acceptable; both being absent indicates the verification was
    # removed.
    assert "wmic" in src.lower() or "Get-SmbShare" in src, (
        "F-009 REGRESSION: configure_server_machine no longer calls "
        "wmic or Get-SmbShare to verify the share's backing path. "
        "The legacy 'name exists == OK' bug is reachable again."
    )


def test_F009_mismatch_path_marks_setup_failed():
    """The mismatch branch returns SetupResult(ok=False, ...) with a
    message that tells the operator what to do."""
    src = _read_server_setup_source()
    # Find the configure_server_machine source.
    idx = src.find("def configure_server_machine(")
    assert idx != -1
    body = src[idx: idx + 12000]
    assert "actual_path" in body, (
        "F-009: verifier must read the actual path before deciding"
    )
    assert "ok=False" in body, (
        "F-009: mismatch branch must set ok=False"
    )
    # And the operator-facing message must mention the share name +
    # the mismatch so the next debugging step is obvious.
    assert "share" in body.lower() and "mismatched" in body.lower(), (
        "F-009: failure message should describe a mismatched share"
    )


# ─────────────────────────────────────────────────────────────────────
# Behavioural test — exercise the verification path with a stub.
# ─────────────────────────────────────────────────────────────────────


def test_F009_setup_rejects_mismatched_share_via_stubbed_wmic(monkeypatch, tmp_path):
    """Drive ``configure_server_machine`` end-to-end with the batch +
    elevation steps stubbed out, and a WMIC stub that reports a
    mismatched share path. The result MUST be ``ok=False`` even
    though the batch returned OK."""
    from utils import server_setup

    # The batch never runs; force is_supported True + stub the helpers
    # so configure_server_machine reaches the verification path.
    monkeypatch.setattr(server_setup, "is_supported", lambda: True)
    monkeypatch.setattr(server_setup, "_run_elevated", lambda _p: 0)

    # The status file is written by the batch — synthesise it here so
    # the success-path entry condition (``status.upper().startswith("OK")``)
    # holds.
    real_tempdir = pytest.MonkeyPatch().context()  # not used; placeholder

    # We patch tempfile.TemporaryDirectory to return a path under
    # tmp_path so we control the status file location.
    import contextlib
    import tempfile as _tempfile

    @contextlib.contextmanager
    def _fake_tempdir(prefix=""):
        d = tmp_path / "setup_dir"
        d.mkdir(parents=True, exist_ok=True)
        try:
            yield str(d)
        finally:
            pass

    monkeypatch.setattr(_tempfile, "TemporaryDirectory", _fake_tempdir)

    # Stub subprocess.run so:
    #   * ``wmic share where name='TMFiles' get path /value`` → returns
    #     a Path that DOESN'T match the expected parent.
    import subprocess as _subprocess

    _calls: list[list[str]] = []

    class _StubResult:
        def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0):
            self.stdout = stdout
            self.stderr = stderr
            self.returncode = returncode

    def _fake_run(cmd, *a, **kw):
        _calls.append(list(cmd))
        if "wmic" in cmd[0].lower():
            return _StubResult(
                stdout="\r\nPath=C:\\SomeOldFolder\r\n\r\n",
                returncode=0,
            )
        return _StubResult(returncode=0)

    monkeypatch.setattr(_subprocess, "run", _fake_run)

    # Pre-create the status file the batch would have written.
    status_dir = tmp_path / "setup_dir"
    status_dir.mkdir(parents=True, exist_ok=True)
    (status_dir / "status.txt").write_text("OK", encoding="ascii")

    # Now invoke. We request ``files_root_local = C:\TrademarkFiles\case_files``
    # — its parent is ``C:\TrademarkFiles``, which does NOT match the
    # WMIC-reported ``C:\SomeOldFolder``. Expect ok=False.
    result = server_setup.configure_server_machine(
        files_root=r"C:\TrademarkFiles\case_files",
        staging_root=r"C:\TrademarkFiles\_staging",
        share_name="TMFiles",
    )
    assert result.ok is False, (
        f"F-009 REGRESSION: configure_server_machine returned ok=True "
        f"when WMIC reported a mismatched share path. Wizard would "
        f"silently advance with the wrong UNC route."
    )
    assert "C:\\SomeOldFolder" in (result.details or ""), (
        f"F-009: failure details should include the actual share "
        f"path so the operator can diagnose. Got: {result.details!r}"
    )
    # And WMIC was actually called.
    assert any("wmic" in c[0].lower() for c in _calls), (
        "F-009: verifier did not call wmic"
    )


def test_F009_setup_accepts_matching_share_via_stubbed_wmic(monkeypatch, tmp_path):
    """Sanity: when WMIC reports the EXPECTED path, the success path
    runs as before."""
    from utils import server_setup

    monkeypatch.setattr(server_setup, "is_supported", lambda: True)
    monkeypatch.setattr(server_setup, "_run_elevated", lambda _p: 0)

    import contextlib
    import tempfile as _tempfile

    @contextlib.contextmanager
    def _fake_tempdir(prefix=""):
        d = tmp_path / "setup_dir2"
        d.mkdir(parents=True, exist_ok=True)
        try:
            yield str(d)
        finally:
            pass

    monkeypatch.setattr(_tempfile, "TemporaryDirectory", _fake_tempdir)

    import subprocess as _subprocess

    class _StubResult:
        def __init__(self, stdout: str = "", returncode: int = 0):
            self.stdout = stdout
            self.stderr = ""
            self.returncode = returncode

    def _fake_run(cmd, *a, **kw):
        if "wmic" in cmd[0].lower():
            # Match the expected parent.
            return _StubResult(stdout="\r\nPath=C:\\TrademarkFiles\r\n\r\n")
        return _StubResult()

    monkeypatch.setattr(_subprocess, "run", _fake_run)
    (tmp_path / "setup_dir2").mkdir(parents=True, exist_ok=True)
    (tmp_path / "setup_dir2" / "status.txt").write_text("OK", encoding="ascii")

    result = server_setup.configure_server_machine(
        files_root=r"C:\TrademarkFiles\case_files",
        staging_root=r"C:\TrademarkFiles\_staging",
        share_name="TMFiles",
    )
    assert result.ok is True
    assert "verified target" in (result.message or "").lower(), (
        "F-009 sanity: success message should reflect that the share "
        "target was verified."
    )
