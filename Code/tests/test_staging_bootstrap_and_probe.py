"""2026-04-23 — Server staging bootstrap + probe error classification.

Two fixes, one user-visible symptom:

1. **Server bootstrap (main.py):** when the server app starts in
   ``APP_ROLE == 'server'`` mode, it MUST ensure ``staging_local``
   exists on disk before starting the RPC service. Prior to this fix,
   admins who set up the SMB share manually (``net share`` instead of
   clicking the wizard's "Auto-Setup" button) left ``_staging``
   missing, and every client upload failed silently deep inside
   ``upload_staging.stage_for_upload``.

2. **Probe error classification (upload_staging.probe_share_access):**
   pre-fix the single ``_path_exists`` on the full UNC could time out
   during SMB's cold-handshake (credential negotiation + tree-connect)
   when the subfolder was merely missing. That produced a
   MISLEADING "Cannot reach the shared staging folder / network or
   file-server status" error. Post-fix the probe runs in two phases
   (parent share reachability → subfolder existence), so a missing
   subfolder now produces a dedicated actionable message.

These tests pin BOTH fixes: a regression in either half would let the
original user experience (silent upload failures, misleading
Test-Connection errors) return.
"""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest


# ── (1) Server bootstrap: main.py must mkdir staging_local at startup ──

class TestServerStagingBootstrapSourceShape:
    """Source-inspection pins for the server-mode bootstrap. A full
    behavioural test would require booting an in-process server with a
    real filesystem; the shape pins catch the common regressions
    (bootstrap code accidentally deleted, moved after RPC start,
    gated on the wrong role, etc.).
    """

    def test_main_contains_server_staging_bootstrap(self):
        """The server-mode branch must call ``mkdir`` on the
        ``staging_local`` path before starting the RPC service.
        """
        main_src = Path(__file__).resolve().parents[1] / 'main.py'
        src = main_src.read_text(encoding='utf-8')
        # Feature markers: role gate + get_staging_paths + mkdir
        assert "if APP_ROLE == 'server':" in src
        assert 'get_staging_paths' in src, (
            '2026-04-23 regression: main.py no longer reads '
            'staging_local via app_config.get_staging_paths before '
            'starting the RPC. Missing _staging would silently break '
            'client uploads again.'
        )
        # The mkdir call — idempotent, accepts parents.
        assert 'mkdir(parents=True, exist_ok=True)' in src

    def test_bootstrap_runs_before_rpc_start(self):
        """Source order matters: the bootstrap must land BEFORE the
        ``start_rpc_server`` call so clients don't accept write work
        against a missing folder. Ordering is structural — we verify
        the block positions in main.py source.
        """
        main_src = Path(__file__).resolve().parents[1] / 'main.py'
        src = main_src.read_text(encoding='utf-8')
        bootstrap_marker = 'Server staging directory ready'
        # Use the actual call-site pattern to avoid matching the same
        # name in unrelated docstrings or comments earlier in the file.
        rpc_start_marker = '_rpc_launcher.start_rpc_server('
        bootstrap_pos = src.find(bootstrap_marker)
        rpc_start_pos = src.find(rpc_start_marker)
        assert bootstrap_pos > 0, 'bootstrap log line missing'
        assert rpc_start_pos > 0, 'start_rpc_server call missing'
        assert bootstrap_pos < rpc_start_pos, (
            '2026-04-23 regression: staging bootstrap moved AFTER '
            'RPC start. Clients could begin uploads against a '
            'missing folder during the race window.'
        )

    def test_bootstrap_tolerates_config_missing(self):
        """Standalone / partially-configured servers must NOT abort
        startup because staging_local is absent. The try/except
        around ``ConfigError`` handles this gracefully.
        """
        main_src = Path(__file__).resolve().parents[1] / 'main.py'
        src = main_src.read_text(encoding='utf-8')
        assert 'app_config.ConfigError' in src, (
            '2026-04-23 regression: bootstrap no longer guards '
            'against ConfigError. A standalone-configured server '
            'could now crash at startup due to missing staging_local.'
        )

    def test_bootstrap_does_not_block_rpc_on_mkdir_failure(self):
        """If ``mkdir`` fails (permissions, disk full), the RPC must
        still start — read-only clients can still work, and the
        CRITICAL log tells the admin to fix the storage layer.
        Verified by the shape: except catches generic Exception and
        logs CRITICAL instead of re-raising.
        """
        main_src = Path(__file__).resolve().parents[1] / 'main.py'
        src = main_src.read_text(encoding='utf-8')
        # Find the bootstrap block by its marker and verify the next
        # except catches Exception (not just ConfigError).
        bootstrap_idx = src.find('Server staging directory ready')
        assert bootstrap_idx > 0
        # Within ~2 KB window after the marker, there must be both a
        # ConfigError except AND a generic Exception except that logs
        # at CRITICAL level (mkdir failure surface).
        window = src[bootstrap_idx:bootstrap_idx + 2500]
        assert 'except app_config.ConfigError' in window
        assert 'except Exception' in window
        assert 'logger.critical' in window, (
            '2026-04-23 regression: mkdir failure no longer logs at '
            'CRITICAL level. Admins would lose the only actionable '
            'signal that uploads are about to break.'
        )


# ── (2) Probe classification: share-missing vs subfolder-missing ───────

class TestProbeShareAccessClassification:
    """Behavioural tests on ``probe_share_access``. We simulate the
    two-phase probe by monkey-patching the internals: each phase's
    outcome (exists / timeout) maps to a specific user-facing error.
    """

    def test_subfolder_missing_raises_specific_message(self, monkeypatch):
        """When the parent share is reachable but the subfolder is
        absent, the error message MUST name the subfolder explicitly
        and point the user at the server app / Auto-Setup, NOT at
        the network.
        """
        from utils import upload_staging

        # Phase 1: parent share reachable (returns True).
        # Phase 2: subfolder missing (returns False).
        call_log: list[str] = []

        def fake_path_exists(path, *, auth_path=None):
            call_log.append(str(path))
            # First call is the parent share root; second is the
            # target subfolder. The final path segment tells them
            # apart.
            if 'staging' in str(path).lower():
                return False
            return True

        monkeypatch.setattr(upload_staging, '_path_exists', fake_path_exists)

        with pytest.raises(FileNotFoundError) as excinfo:
            upload_staging.probe_share_access(
                r'\\BRAI29\TMFiles\_staging', timeout=5.0,
            )

        msg = str(excinfo.value)
        # The message must name the subfolder and guide the user.
        assert '_staging' in msg
        assert 'server' in msg.lower()
        assert 'Auto-Setup' in msg or 'auto-setup' in msg.lower()
        # Must NOT falsely blame the network.
        assert 'network' not in msg.lower()
        # Verified both phases actually ran.
        assert len(call_log) == 2, (
            f'probe should run two phases, observed {len(call_log)}: '
            f'{call_log}'
        )

    def test_share_unreachable_raises_network_message(self, monkeypatch):
        """When the parent share itself is unreachable (TCP 445
        blocked, server off), the error MUST say so — the old
        behaviour for this real network case is preserved.
        """
        from utils import upload_staging

        def fake_run_with_timeout(fn, *, timeout, label):
            # Phase 1 (share root) times out.
            if label == 'share-root-probe':
                raise upload_staging.UNCOperationTimeout(
                    'simulated cold-handshake timeout'
                )
            return True  # should never reach phase 2

        monkeypatch.setattr(
            upload_staging, '_run_with_timeout', fake_run_with_timeout,
        )

        with pytest.raises(RuntimeError) as excinfo:
            upload_staging.probe_share_access(
                r'\\BRAI29\TMFiles\_staging', timeout=5.0,
            )

        msg = str(excinfo.value)
        # Must mention network / file-server as the real cause.
        assert 'network' in msg.lower() or 'file-server' in msg.lower()
        # Must name the SHARE (parent), not the subfolder, because
        # the subfolder was never probed.
        assert 'TMFiles' in msg

    def test_parent_share_missing_raises_share_not_found(self, monkeypatch):
        """Rare but possible: phase 1 finishes in time but reports
        the share itself does not exist. The error must be distinct
        from the timeout case and from the subfolder-missing case.
        """
        from utils import upload_staging

        def fake_path_exists(path, *, auth_path=None):
            # Share root itself reports non-existence.
            return False

        monkeypatch.setattr(upload_staging, '_path_exists', fake_path_exists)

        with pytest.raises(FileNotFoundError) as excinfo:
            upload_staging.probe_share_access(
                r'\\BRAI29\TMFiles\_staging', timeout=5.0,
            )

        msg = str(excinfo.value)
        # Must identify the SHARE (parent) — the subfolder was never
        # reached.
        assert 'TMFiles' in msg
        # Must NOT blame the subfolder (it was never probed).
        assert 'subfolder' not in msg.lower()

    def test_happy_path_returns_without_raising(self, monkeypatch):
        """Both phases succeed → probe returns cleanly."""
        from utils import upload_staging

        monkeypatch.setattr(
            upload_staging, '_path_exists',
            lambda path, *, auth_path=None: True,
        )

        # Must not raise.
        upload_staging.probe_share_access(
            r'\\BRAI29\TMFiles\_staging', timeout=5.0,
        )

    def test_subfolder_probe_timeout_names_parent_context(self, monkeypatch):
        """Edge case: share was reachable in phase 1 but phase 2
        times out (e.g. AV scanning the subfolder). The error must
        reflect "share OK, subfolder probe timed out" so the admin
        knows the issue is localized, not a global network problem.
        """
        from utils import upload_staging

        def fake_run_with_timeout(fn, *, timeout, label):
            if label == 'share-root-probe':
                return True
            if label == 'staging-subfolder-probe':
                raise upload_staging.UNCOperationTimeout(
                    'simulated subfolder probe timeout'
                )
            raise AssertionError(f'unexpected label: {label!r}')

        monkeypatch.setattr(
            upload_staging, '_run_with_timeout', fake_run_with_timeout,
        )

        with pytest.raises(RuntimeError) as excinfo:
            upload_staging.probe_share_access(
                r'\\BRAI29\TMFiles\_staging', timeout=5.0,
            )

        msg = str(excinfo.value)
        # The new phase-2 timeout message must note that the share
        # was reachable — distinguishes from the generic "network"
        # branch.
        assert 'reachable' in msg.lower()
        # And should hint at the likely cause (antivirus / handle).
        assert 'antivirus' in msg.lower() or 'handle' in msg.lower()


# ── (3) Source-inspection pin: probe must run two phases ───────────────

class TestProbeTwoPhaseShape:
    """Pin the two-phase shape. A refactor that collapses back to a
    single _path_exists on the full UNC would reintroduce the
    misleading "network timeout" error for missing subfolders.
    """

    def test_probe_has_two_distinct_labels(self):
        from utils import upload_staging
        src = inspect.getsource(upload_staging.probe_share_access)
        assert 'share-root-probe' in src, (
            '2026-04-23 regression: probe_share_access no longer '
            'performs the parent-share phase. Missing subfolders '
            'would once again be misreported as "network / '
            'file-server" timeouts.'
        )
        assert 'staging-subfolder-probe' in src
