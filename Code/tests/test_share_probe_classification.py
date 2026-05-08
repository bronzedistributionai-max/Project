"""2026-04-23 — Classified shared-folder probe (5 distinct outcomes).

Pre-fix the UI surfaced every probe failure as a single
"Shared folder: FAIL\\n<raw exception text>" line. The text varied by
failure mode but the surface was uniform — UI code could not show
remediation tailored to the actual cause without fragile string
matching on the message body.

Post-fix the probe raises one of FOUR specific exception subclasses
(``ShareUnreachableError``, ``ShareNotFoundError``,
``StagingSubfolderMissingError``, ``StagingSubfolderProbeHangError``)
plus the pre-existing ``UNCAuthenticationError``, and a new
``probe_share_access_classified`` wrapper translates each to a
``ShareProbeStatus`` enum + tailored ``user_message``. The
classifier uses ``isinstance`` checks only — never parses message
text — so a future wording tweak cannot drift the classification.

These tests pin every classification path. A regression in either the
exception raise-site (probe) or the classifier mapping trips at least
one assertion.
"""

from __future__ import annotations

import pytest


# ── (1) Each exception subclass is preserved on raise ──────────────────

class TestProbeRaisesSpecificSubclass:
    """``probe_share_access`` MUST raise the specific subclass — not a
    generic ``RuntimeError`` / ``FileNotFoundError`` — so the
    classifier can dispatch by ``isinstance``.
    """

    def test_share_unreachable_subclass_raised_on_phase1_timeout(
        self, monkeypatch,
    ):
        from utils import upload_staging

        def fake_run_with_timeout(fn, *, timeout, label):
            if label == 'share-root-probe':
                raise upload_staging.UNCOperationTimeout('simulated')
            return True

        monkeypatch.setattr(
            upload_staging, '_run_with_timeout', fake_run_with_timeout,
        )

        with pytest.raises(upload_staging.ShareUnreachableError):
            upload_staging.probe_share_access(
                r'\\srv\TMFiles\_staging', timeout=5.0,
            )

    def test_share_not_found_subclass_raised_when_parent_returns_false(
        self, monkeypatch,
    ):
        from utils import upload_staging
        monkeypatch.setattr(
            upload_staging, '_path_exists',
            lambda path, *, auth_path=None: False,
        )

        with pytest.raises(upload_staging.ShareNotFoundError):
            upload_staging.probe_share_access(
                r'\\srv\TMFiles\_staging', timeout=5.0,
            )

    def test_subfolder_missing_subclass_raised_on_phase2_false(
        self, monkeypatch,
    ):
        from utils import upload_staging

        def fake_path_exists(path, *, auth_path=None):
            # parent reachable, subfolder missing.
            return '_staging' not in str(path).lower()

        monkeypatch.setattr(
            upload_staging, '_path_exists', fake_path_exists,
        )

        with pytest.raises(upload_staging.StagingSubfolderMissingError):
            upload_staging.probe_share_access(
                r'\\srv\TMFiles\_staging', timeout=5.0,
            )

    def test_subfolder_probe_hang_subclass_raised_on_phase2_timeout(
        self, monkeypatch,
    ):
        from utils import upload_staging

        def fake_run_with_timeout(fn, *, timeout, label):
            if label == 'share-root-probe':
                return True
            if label == 'staging-subfolder-probe':
                raise upload_staging.UNCOperationTimeout('AV grip')
            raise AssertionError(f'unexpected label {label!r}')

        monkeypatch.setattr(
            upload_staging, '_run_with_timeout', fake_run_with_timeout,
        )

        with pytest.raises(upload_staging.StagingSubfolderProbeHangError):
            upload_staging.probe_share_access(
                r'\\srv\TMFiles\_staging', timeout=5.0,
            )


# ── (2) Subclasses are backward-compatible with the old base types ─────

class TestSubclassBackwardCompatibility:
    """Old callers that catch ``RuntimeError`` / ``FileNotFoundError``
    must continue to match. Subclassing preserves that.
    """

    def test_share_unreachable_is_runtime_error(self):
        from utils import upload_staging
        assert issubclass(
            upload_staging.ShareUnreachableError, RuntimeError,
        )

    def test_share_not_found_is_file_not_found_error(self):
        from utils import upload_staging
        assert issubclass(
            upload_staging.ShareNotFoundError, FileNotFoundError,
        )

    def test_subfolder_missing_is_file_not_found_error(self):
        from utils import upload_staging
        assert issubclass(
            upload_staging.StagingSubfolderMissingError,
            FileNotFoundError,
        )

    def test_subfolder_hang_is_runtime_error(self):
        from utils import upload_staging
        assert issubclass(
            upload_staging.StagingSubfolderProbeHangError, RuntimeError,
        )


# ── (3) Classifier maps every exception to the right enum ──────────────

class TestClassifierMapping:
    """``probe_share_access_classified`` translates every exception
    subclass to the matching ``ShareProbeStatus``. We exercise each
    branch by monkey-patching ``probe_share_access`` to raise the
    specific subclass — keeps tests independent of the underlying
    SMB/path machinery.
    """

    def test_classifier_maps_share_unreachable_to_network_unreachable(
        self, monkeypatch,
    ):
        from utils import upload_staging

        def fake_probe(unc, *, timeout=5.0):
            raise upload_staging.ShareUnreachableError('boom')

        monkeypatch.setattr(
            upload_staging, 'probe_share_access', fake_probe,
        )

        result = upload_staging.probe_share_access_classified(r'\\srv\s\_st')
        assert result.status is upload_staging.ShareProbeStatus.NETWORK_UNREACHABLE
        assert not result.ok
        assert 'TCP port 445' in result.user_message
        assert 'boom' in result.technical_detail

    def test_network_unreachable_message_covers_auth_timeout_honestly(self):
        """2026-04-23 honesty fix — pinned after client-side evidence
        proved the probe's phase-1 timeout cannot distinguish a truly
        unreachable server from an SMB authentication negotiation
        that ran past the budget. The user's setup had:
          * Test-NetConnection BRAI29 -Port 445 = True (net OK)
          * Explorer opened the share after credential entry (auth OK)
          * App still reported NETWORK_UNREACHABLE

        The classifier cannot reliably differentiate those two causes
        from a single ``UNCOperationTimeout`` alone. The user-facing
        message therefore MUST name BOTH causes — a message that
        blames only the network is a regression because it sends
        users down the wrong diagnostic path (checking firewall
        when they actually need to cache credentials).

        This test pins the message shape. A future edit that reverts
        to a network-only wording trips this test.
        """
        from utils import upload_staging
        msg = upload_staging._PROBE_USER_MESSAGES[
            upload_staging.ShareProbeStatus.NETWORK_UNREACHABLE
        ]
        lowered = msg.lower()
        # The network/firewall branch must be named.
        assert 'server' in lowered or 'firewall' in lowered or 'tcp' in lowered, (
            'NETWORK_UNREACHABLE message no longer mentions the '
            'network cause. Users with a genuine server-off or '
            'firewall-blocked TCP 445 lose their remediation hint.'
        )
        # The auth branch MUST also be named — this is the fix.
        assert 'authentication' in lowered or 'credential' in lowered, (
            '2026-04-23 regression: NETWORK_UNREACHABLE message no '
            'longer mentions the auth-timeout cause. Users whose '
            'probe timed out during SMB auth negotiation (no cached '
            'credentials for the server) will be misdirected into '
            'checking network/firewall instead of opening the share '
            'in Explorer to cache credentials. See the honesty-fix '
            'commit for the evidence chain.'
        )
        # Must guide the user to the concrete auth remediation —
        # Explorer + Remember credentials.
        assert 'explorer' in lowered, (
            'Auth remediation step missing: the message must point '
            'users at File Explorer (the interactive auth path) '
            'since non-interactive Path.exists cannot prompt for '
            'credentials.'
        )

    def test_classifier_maps_share_not_found_to_share_not_found(
        self, monkeypatch,
    ):
        from utils import upload_staging

        def fake_probe(unc, *, timeout=5.0):
            raise upload_staging.ShareNotFoundError('no share')

        monkeypatch.setattr(
            upload_staging, 'probe_share_access', fake_probe,
        )

        result = upload_staging.probe_share_access_classified(r'\\srv\s\_st')
        assert result.status is upload_staging.ShareProbeStatus.SHARE_NOT_FOUND
        assert 'share name' in result.user_message.lower()

    def test_classifier_maps_subfolder_missing_to_subfolder_missing(
        self, monkeypatch,
    ):
        from utils import upload_staging

        def fake_probe(unc, *, timeout=5.0):
            raise upload_staging.StagingSubfolderMissingError('no subfolder')

        monkeypatch.setattr(
            upload_staging, 'probe_share_access', fake_probe,
        )

        result = upload_staging.probe_share_access_classified(r'\\srv\s\_st')
        assert result.status is upload_staging.ShareProbeStatus.STAGING_SUBFOLDER_MISSING
        assert 'subfolder' in result.user_message.lower()

    def test_classifier_maps_subfolder_hang_to_subfolder_unresponsive(
        self, monkeypatch,
    ):
        """2026-04-23 follow-up: ``StagingSubfolderProbeHangError`` now
        maps to its OWN status (``STAGING_SUBFOLDER_UNRESPONSIVE``),
        NOT folded into ``STAGING_SUBFOLDER_MISSING``. The harsh
        self-review flagged the folding as misleading: the admin
        actions diverge (MISSING → create folder; UNRESPONSIVE →
        pause AV / close handles). Restarting the server to create
        an already-existing folder is wrong advice.

        The split ensures the UI surfaces the correct remediation per
        failure mode.
        """
        from utils import upload_staging

        def fake_probe(unc, *, timeout=5.0):
            raise upload_staging.StagingSubfolderProbeHangError('hung')

        monkeypatch.setattr(
            upload_staging, 'probe_share_access', fake_probe,
        )

        result = upload_staging.probe_share_access_classified(r'\\srv\s\_st')
        # New status — distinct from MISSING.
        assert result.status is upload_staging.ShareProbeStatus.STAGING_SUBFOLDER_UNRESPONSIVE
        # User message must NOT tell the user to restart the server
        # (that was the misleading advice when this was folded into
        # MISSING; the folder already exists, server restart is useless).
        assert 'will not help' in result.user_message.lower() or \
               'will NOT help' in result.user_message
        # Should mention the likely cause so the admin knows what to
        # investigate.
        assert 'antivirus' in result.user_message.lower() or \
               'exclusive handle' in result.user_message.lower()
        assert 'StagingSubfolderProbeHangError' in result.technical_detail

    def test_classifier_maps_auth_error_to_credentials_rejected(
        self, monkeypatch,
    ):
        from utils import upload_staging

        def fake_probe(unc, *, timeout=5.0):
            raise upload_staging.UNCAuthenticationError(
                'Cannot access ... rejected creds'
            )

        monkeypatch.setattr(
            upload_staging, 'probe_share_access', fake_probe,
        )

        result = upload_staging.probe_share_access_classified(r'\\srv\s\_st')
        assert result.status is upload_staging.ShareProbeStatus.CREDENTIALS_REJECTED
        assert 'credentials' in result.user_message.lower()
        assert 'remember credentials' in result.user_message.lower()

    def test_classifier_returns_ok_on_success(self, monkeypatch):
        from utils import upload_staging

        def fake_probe(unc, *, timeout=5.0):
            return None  # probe success

        monkeypatch.setattr(
            upload_staging, 'probe_share_access', fake_probe,
        )

        result = upload_staging.probe_share_access_classified(r'\\srv\s\_st')
        assert result.status is upload_staging.ShareProbeStatus.OK
        assert result.ok
        assert result.technical_detail == ''

    def test_classifier_falls_back_to_unknown_on_unexpected_exception(
        self, monkeypatch,
    ):
        """Unanticipated exceptions (a future code path or a config
        corruption) MUST not crash the UI. The classifier folds them
        into ``UNKNOWN``.

        2026-04-23 follow-up: the log level is now ``error`` (not
        ``warning``) with ``exc_info=True`` so Sentry + support get
        the full traceback. Chronic UNKNOWN spikes are a legitimate
        signal — the warning level would have been lost in noise.
        """
        from utils import upload_staging

        def fake_probe(unc, *, timeout=5.0):
            raise ValueError('unexpected from a future code path')

        monkeypatch.setattr(
            upload_staging, 'probe_share_access', fake_probe,
        )

        result = upload_staging.probe_share_access_classified(r'\\srv\s\_st')
        assert result.status is upload_staging.ShareProbeStatus.UNKNOWN
        assert 'ValueError' in result.technical_detail

    def test_classifier_logs_unknown_at_error_level_with_exc_info(
        self, monkeypatch, caplog,
    ):
        """Upgrade from ``warning`` to ``error`` with ``exc_info=True``
        is load-bearing: chronic UNKNOWN is a signal we want loud in
        Sentry, not quietly warning-level in the noise floor.
        """
        import logging
        from utils import upload_staging

        def fake_probe(unc, *, timeout=5.0):
            raise RuntimeError('some unclassified failure')

        monkeypatch.setattr(
            upload_staging, 'probe_share_access', fake_probe,
        )

        with caplog.at_level(logging.ERROR, logger='utils.upload_staging'):
            result = upload_staging.probe_share_access_classified(r'\\srv\s\_st')

        assert result.status is upload_staging.ShareProbeStatus.UNKNOWN
        # Must have logged at ERROR level at least once during the
        # classified call.
        error_records = [
            r for r in caplog.records
            if r.levelno >= logging.ERROR
            and 'probe_share_access_classified' in r.message
        ]
        assert len(error_records) >= 1, (
            '2026-04-23 regression: UNKNOWN fallback no longer logs at '
            'ERROR level. Chronic unclassified failures would sink '
            'into the warning-level noise floor and miss Sentry.'
        )
        # ``exc_info=True`` must populate the traceback so support
        # can see the stack.
        assert error_records[0].exc_info is not None, (
            'UNKNOWN log line missing exc_info=True — the traceback '
            'is the diagnostic data, swallowing it defeats the purpose'
        )

    def test_classifier_absorbs_programming_errors_does_not_raise(
        self, monkeypatch,
    ):
        """Documented KNOWN LIMITATION: programming errors
        (TypeError / ValueError / AttributeError) are ABSORBED into
        UNKNOWN rather than re-raised.

        The call-site audit (2026-04-23) found ``_TestWorker.run()``
        has no try/except around ``probe_client_connection``. A
        re-raise here would propagate out of ``QThread.run()`` with
        the ``done`` signal NEVER firing — the UI would stay stuck
        in "Testing..." indefinitely. Log-only is the safer trade.

        If this behaviour is ever upgraded to re-raise for programming
        errors, ``_TestWorker`` (and any future worker) must be
        audited for try/except coverage first.
        """
        from utils import upload_staging

        def raises_type_error(unc, *, timeout=5.0):
            raise TypeError('hypothetical refactor bug')

        monkeypatch.setattr(
            upload_staging, 'probe_share_access', raises_type_error,
        )

        # Must NOT propagate TypeError — UI safety.
        result = upload_staging.probe_share_access_classified(r'\\srv\s\_st')
        assert result.status is upload_staging.ShareProbeStatus.UNKNOWN
        assert 'TypeError' in result.technical_detail


# ── (4) Status enum surface ────────────────────────────────────────────

class TestShareProbeStatusEnum:
    """The enum is the API surface the UI maps against. Pin its
    membership so a code-search for any single status finds every
    site that has to handle it.
    """

    def test_enum_contains_required_states(self):
        from utils import upload_staging
        names = {s.name for s in upload_staging.ShareProbeStatus}
        # Six failure modes + OK + UNKNOWN safety net. MISSING and
        # UNRESPONSIVE were split from a single value in the
        # 2026-04-23 follow-up — see ShareProbeStatus docstring.
        assert names == {
            'OK',
            'NETWORK_UNREACHABLE',
            'SHARE_NOT_FOUND',
            'CREDENTIALS_REJECTED',
            'STAGING_SUBFOLDER_MISSING',
            'STAGING_SUBFOLDER_UNRESPONSIVE',
            'UNKNOWN',
        }

    def test_each_status_has_a_user_message(self):
        from utils import upload_staging
        for status in upload_staging.ShareProbeStatus:
            assert status in upload_staging._PROBE_USER_MESSAGES, (
                f'F-share-probe-classify regression: status {status} '
                f'has no user-facing message in _PROBE_USER_MESSAGES. '
                f'The UI would render "None" if this status fires.'
            )
            msg = upload_staging._PROBE_USER_MESSAGES[status]
            assert isinstance(msg, str) and msg.strip()


# ── (5) Auth detection WinError coverage (Phase 3) ─────────────────────

class TestAuthDetectionWinErrorCoverage:
    """Pin the exact WinError codes recognised as SMB credential
    rejection. Conservative list by design — WinError 5
    (ACCESS_DENIED) is EXCLUDED because it is ambiguous between
    "bad credentials" and "login OK but ACL denied". Documented in
    ``_UNC_AUTH_WINERRORS``.
    """

    @pytest.mark.parametrize('winerror,expected', [
        # Authentication failures — MUST be detected.
        (86, True),    # Network password not correct
        (1326, True),  # Logon failure: unknown user / bad password
        (1327, True),  # Logon failure: account restriction
        (1331, True),  # Logon failure: account disabled
        # Not-auth codes — MUST NOT be detected as auth.
        (5, False),    # ACCESS_DENIED — ambiguous, excluded by design
        (2, False),    # FILE_NOT_FOUND
        (3, False),    # PATH_NOT_FOUND
        (53, False),   # BAD_NETPATH
        (67, False),   # BAD_NET_NAME
        (1231, False), # NETWORK_UNREACHABLE
    ])
    def test_winerror_detected_as_auth_failure(self, winerror, expected):
        """Each authentication WinError code in _UNC_AUTH_WINERRORS is
        detected by ``_is_unc_auth_error``; other codes (especially
        the ambiguous ACCESS_DENIED) are NOT.
        """
        from utils import upload_staging

        # Build an OSError with the WinError attribute the OS would
        # attach. On non-Windows pytest runners ``OSError.winerror``
        # isn't populated by the OS, but we can set it explicitly.
        exc = OSError()
        exc.winerror = winerror
        assert upload_staging._is_unc_auth_error(exc) is expected, (
            f'WinError {winerror} classification drifted: expected '
            f'{expected}, got {not expected}. Review '
            f'_UNC_AUTH_WINERRORS membership.'
        )

    def test_winerror_5_explicitly_excluded(self):
        """Pin the design decision: ERROR_ACCESS_DENIED (5) is NOT in
        the auth set, even though some SMB stacks map creds-rejected
        to it. The cost of false-positives (misleading users about
        ACL issues) outweighs the coverage gain.

        If a future policy flips this decision, this test must also
        flip — forcing a deliberate review rather than a silent
        widening.
        """
        from utils import upload_staging
        assert 5 not in upload_staging._UNC_AUTH_WINERRORS, (
            '2026-04-23 design regression: WinError 5 (ACCESS_DENIED) '
            'was added to _UNC_AUTH_WINERRORS. This is ambiguous '
            'between "bad credentials" and "ACL denied after login '
            'OK" — adding it causes false CREDENTIALS_REJECTED '
            'classifications for legitimate ACL issues. Exclude it '
            'and add a dedicated SHARE_ACL_DENIED status instead.'
        )

    def test_english_text_fallback_detects_auth(self):
        """On Windows systems where the ``winerror`` attribute is
        absent but the message is English, the text substrings still
        fire. Guards against regressions in the fallback patterns.
        """
        from utils import upload_staging
        for msg in [
            'Logon failure: unknown user name or bad password.',
            'The specified network password is not correct.',
            'User name or password is incorrect — please retry.',
        ]:
            exc = OSError(msg)
            # No winerror attribute — forces the text fallback.
            assert upload_staging._is_unc_auth_error(exc) is True, (
                f'Text fallback missed auth message: {msg!r}'
            )


# ── (6) Integration: probe + classifier end-to-end (Phase 4) ───────────

class TestProbeClassifierIntegration:
    """2026-04-23 follow-up: exercise the FULL pipeline —
    ``_path_exists`` → ``probe_share_access`` → classifier → status.

    Every other test in this file monkey-patches ``probe_share_access``
    itself. That leaves a gap: if the probe's internal SUBCLASS
    choice ever drifts from the classifier's ``isinstance`` mapping
    (drift between layers), the unit tests would still pass because
    each layer is probed independently.

    This suite fills that gap with ONE integration test that stubs
    ONLY the lowest layer (``_path_exists``) and ``_run_with_timeout``
    — letting ``probe_share_access`` run its real two-phase logic,
    raise its real exception subclass, and flow through the real
    classifier. A drift between any two layers fails at least one
    assertion here.

    Intentionally SMALL — one test with multiple phases, not a full
    suite. The goal is tripwire coverage, not re-testing every path
    the unit suites already cover.
    """

    def test_end_to_end_auth_oserror_flows_to_credentials_rejected(
        self, monkeypatch,
    ):
        """2026-04-23 defensive test — pinned after a user report of
        NETWORK_UNREACHABLE when the (suspected) cause was credential
        rejection.

        Diagnosis result: the reported scenario was NOT reproducible
        in the current environment (see scripts/diagnose_share_probe.py
        run on 2026-04-23). The probe classifier currently returns OK
        against the real share. The user's NETWORK_UNREACHABLE
        observation most likely reflected a transient SMB hang
        (> 5 s), not an auth failure — Explorer's credential prompt
        (seen in parallel) does NOT prove the probe saw an auth
        error, since Explorer and the Python probe take different
        paths and may fire at different moments.

        Still, the AUTH-DETECTION PATH itself must be verified end-to-
        end: if ``Path.stat()`` on a UNC raises an OSError whose
        ``winerror`` is a recognised auth code (1326 etc.), the full
        pipeline must classify as CREDENTIALS_REJECTED, NOT UNKNOWN
        or NETWORK_UNREACHABLE.

        This test injects the OSError at the lowest layer
        (``pathlib.Path.stat`` is NOT the injection point — we inject
        at ``_path_exists`` which is the entry to the probe-specific
        logic). The chain:
            _path_exists -> raises auth OSError (WinError 1326)
         -> _is_unc_auth_error returns True
         -> _wrap_unc_auth_error converts to UNCAuthenticationError
         -> probe_share_access propagates the wrap unchanged
         -> classifier catches UNCAuthenticationError
         -> returns CREDENTIALS_REJECTED

        A regression anywhere in that chain (e.g. the ``except OSError``
        in ``_path_exists`` is removed, or Path.exists is substituted
        without preserving the raise semantics, or the classifier
        stops catching UNCAuthenticationError) will make this fail.
        """
        from utils import upload_staging

        def fake_path_exists_raises_auth(path, *, auth_path=None):
            # Build an OSError that matches the shape Windows produces
            # on SMB credential rejection (WinError 1326 is the canonical
            # "unknown user / bad password" code).
            exc = OSError(1326, 'Logon failure: unknown user name or bad password')
            # Python's OSError constructor auto-populates ``winerror``
            # on Windows only if the code is passed correctly. Set
            # explicitly to ensure cross-platform test stability.
            exc.winerror = 1326
            # Route through the production auth-wrap helper so the
            # classifier sees the same type it would in production.
            raise upload_staging._wrap_unc_auth_error(auth_path or path, exc)

        monkeypatch.setattr(
            upload_staging, '_path_exists', fake_path_exists_raises_auth,
        )

        result = upload_staging.probe_share_access_classified(
            r'\\srv\TMFiles\_staging', timeout=5.0,
        )

        assert result.status is upload_staging.ShareProbeStatus.CREDENTIALS_REJECTED, (
            f'Auth-detection chain regression: a WinError 1326 OSError '
            f'at the _path_exists layer did NOT reach the classifier as '
            f'CREDENTIALS_REJECTED. Got status={result.status!r}. '
            f'Check _is_unc_auth_error coverage, UNCAuthenticationError '
            f'propagation through probe_share_access, and the '
            f'classifier\'s except UNCAuthenticationError branch.'
        )
        assert 'credentials' in result.user_message.lower()

    def test_fast_auth_fail_via_real_path_exists_flows_to_credentials_rejected(
        self, monkeypatch,
    ):
        """A+D-lite proof #1 — the primary bug this fix closes.

        Previous behaviour on Python 3.12+:
            Path.exists() swallowed every OSError (including
            WinError 1326 from fast SMB credential rejection) and
            returned False. _path_exists's except OSError was a
            dead branch. The probe raised ShareNotFoundError and
            the UI showed "SHARE_NOT_FOUND: Verify share name on
            the server" -- misleading users with bad cached
            credentials into a server-side debug path.

        Post-fix:
            _path_exists calls Path.stat() directly. The OSError
            surfaces, _is_unc_auth_error recognises WinError 1326,
            _wrap_unc_auth_error converts to UNCAuthenticationError,
            classifier maps to CREDENTIALS_REJECTED.

        The injection point is Path.stat -- NOT _path_exists. This
        exercises the REAL post-fix production flow end-to-end. An
        injection above _path_exists (like the earlier integration
        test) would have passed even in the broken pre-fix code,
        which is exactly the false-confidence issue called out in
        the post-change audit.
        """
        from pathlib import Path as _P

        from utils import upload_staging

        def stat_raises_winerror_1326(self, *, follow_symlinks=True):
            exc = OSError(1326, 'Logon failure: unknown user name or bad password')
            exc.winerror = 1326
            raise exc

        monkeypatch.setattr(_P, 'stat', stat_raises_winerror_1326)

        result = upload_staging.probe_share_access_classified(
            r'\\srv\TMFiles\_staging', timeout=5.0,
        )

        assert result.status is upload_staging.ShareProbeStatus.CREDENTIALS_REJECTED, (
            f'A+D-lite regression: fast auth fail (WinError 1326 from '
            f'Path.stat) did NOT classify as CREDENTIALS_REJECTED. '
            f'Got status={result.status!r}. Most likely cause: '
            f'_path_exists reverted to Path.exists() which swallows '
            f'OSError on Python 3.12+ -- see the docstring for the '
            f'full evidence chain.'
        )
        assert 'credentials' in result.user_message.lower()
        # technical_detail carries the UNCAuthenticationError's
        # instructional text (``_wrap_unc_auth_error`` replaces the
        # raw OSError message with operator-facing guidance). The
        # original winerror is lost at that wrap step -- a separate
        # gap worth tracking, but NOT in the A+D-lite scope. The
        # classification itself (what the UI shows) is correct,
        # which is the whole point of this fix.
        assert 'credentials' in result.technical_detail.lower() or \
               'rejected' in result.technical_detail.lower()

    def test_winerror_53_dns_fail_via_stat_still_surfaces_as_share_not_found(
        self, monkeypatch,
    ):
        """A+D-lite proof #2a -- preserve pre-fix behaviour for non-auth
        OSError. WinError 53 (DNS / server off) must NOT get promoted
        to a more specific classification just because we now use
        Path.stat(). The scope of this fix is auth-only; other
        mis-classifications (53 -> SHARE_NOT_FOUND is slightly
        inaccurate) are deferred.
        """
        from pathlib import Path as _P

        from utils import upload_staging

        def stat_raises_winerror_53(self, *, follow_symlinks=True):
            exc = OSError()
            exc.winerror = 53
            exc.strerror = 'The network path was not found'
            raise exc

        monkeypatch.setattr(_P, 'stat', stat_raises_winerror_53)

        result = upload_staging.probe_share_access_classified(
            r'\\srv\TMFiles\_staging', timeout=5.0,
        )

        # Phase 1 _path_exists returns False (non-auth OSError path)
        # -> ShareNotFoundError -> SHARE_NOT_FOUND. Same as pre-fix.
        assert result.status is upload_staging.ShareProbeStatus.SHARE_NOT_FOUND, (
            f'A+D-lite unintended regression: WinError 53 (DNS fail) '
            f'classification changed from SHARE_NOT_FOUND to '
            f'{result.status!r}. The fix was supposed to change ONLY '
            f'the auth path -- scope creep detected.'
        )

    def test_winerror_67_fake_share_via_stat_still_surfaces_as_share_not_found(
        self, monkeypatch,
    ):
        """A+D-lite proof #2b -- WinError 67 (bad net name, share
        doesn't exist on server) continues to classify as
        SHARE_NOT_FOUND. Accurate classification: the share really
        doesn't exist, the share-level message is correct here.
        """
        from pathlib import Path as _P

        from utils import upload_staging

        def stat_raises_winerror_67(self, *, follow_symlinks=True):
            exc = OSError()
            exc.winerror = 67
            exc.strerror = 'The network name cannot be found'
            raise exc

        monkeypatch.setattr(_P, 'stat', stat_raises_winerror_67)

        result = upload_staging.probe_share_access_classified(
            r'\\srv\TMFiles\_staging', timeout=5.0,
        )

        assert result.status is upload_staging.ShareProbeStatus.SHARE_NOT_FOUND

    def test_winerror_2_fake_subfolder_via_stat_flows_to_subfolder_missing(
        self, monkeypatch,
    ):
        """A+D-lite proof #2c -- a subfolder that genuinely doesn't
        exist (WinError 2) produces the correct phase-2 classification
        (STAGING_SUBFOLDER_MISSING). The parent share stat must
        succeed, then the target stat fails with WinError 2.
        """
        from pathlib import Path as _P

        from utils import upload_staging

        real_stat = _P.stat

        def stat_conditional(self, *, follow_symlinks=True):
            s = str(self).lower()
            if '_staging' in s:
                # Phase 2 target -- subfolder doesn't exist.
                exc = OSError()
                exc.errno = 2
                exc.winerror = 2
                exc.strerror = 'The system cannot find the file specified'
                raise exc
            # Phase 1 parent -- simulate reachable share by returning
            # a valid stat result (CWD's stat result is cheap + real).
            return real_stat(_P('.'))

        monkeypatch.setattr(_P, 'stat', stat_conditional)

        result = upload_staging.probe_share_access_classified(
            r'\\srv\TMFiles\_staging', timeout=5.0,
        )

        assert result.status is upload_staging.ShareProbeStatus.STAGING_SUBFOLDER_MISSING

    def test_real_path_both_phases_succeed_via_stat_flows_to_ok(
        self, monkeypatch,
    ):
        """A+D-lite proof #2d -- the happy path. Both stats succeed,
        classifier returns OK. Guards against a change that
        accidentally treats success as some error state.
        """
        from pathlib import Path as _P

        from utils import upload_staging

        real_stat = _P.stat

        def stat_always_succeeds(self, *, follow_symlinks=True):
            return real_stat(_P('.'))

        monkeypatch.setattr(_P, 'stat', stat_always_succeeds)

        result = upload_staging.probe_share_access_classified(
            r'\\srv\TMFiles\_staging', timeout=5.0,
        )

        assert result.status is upload_staging.ShareProbeStatus.OK

    def test_end_to_end_probe_subfolder_missing_flows_to_correct_status(
        self, monkeypatch,
    ):
        """Stub only ``_path_exists``:
          * parent share (``\\\\srv\\TMFiles``)     → True   (reachable)
          * target subfolder (``...\\_staging``)    → False  (missing)

        Run ``probe_share_access_classified`` — the REAL
        ``probe_share_access`` runs inside, builds the phase-1
        + phase-2 decisions, raises ``StagingSubfolderMissingError``
        (a real raise from real code, not a stub), and the REAL
        classifier dispatches on ``isinstance``.

        A drift in ANY of these layers (probe no longer raises the
        specific subclass; classifier's isinstance tuple drops the
        subclass; ``_path_exists`` contract changes) makes this fail.
        """
        from utils import upload_staging

        calls: list[str] = []

        def fake_path_exists(path, *, auth_path=None):
            # Record both probe phases so we can assert BOTH ran.
            calls.append(str(path))
            # Parent share reachable, subfolder missing.
            if '_staging' in str(path).lower():
                return False
            return True

        monkeypatch.setattr(
            upload_staging, '_path_exists', fake_path_exists,
        )

        result = upload_staging.probe_share_access_classified(
            r'\\srv\TMFiles\_staging', timeout=5.0,
        )

        # End-to-end assertion — the classified status must match
        # the integrated behaviour, not any single layer's output.
        assert result.status is upload_staging.ShareProbeStatus.STAGING_SUBFOLDER_MISSING, (
            f'Integration drift between probe layers and classifier. '
            f'Got status={result.status!r}, expected '
            f'STAGING_SUBFOLDER_MISSING. This usually means the probe '
            f'no longer raises StagingSubfolderMissingError on a '
            f'phase-2 False result, OR the classifier stopped '
            f'catching that subclass. Check '
            f'upload_staging.probe_share_access + '
            f'probe_share_access_classified.'
        )
        # Technical detail must carry the specific exception class so
        # log analysis can still distinguish it from MISSING in the
        # log files.
        assert 'StagingSubfolderMissingError' in result.technical_detail
        # BOTH probe phases must have run (parent + target) — if the
        # probe skipped phase 1, network issues would be misclassified
        # as subfolder missing.
        assert len(calls) == 2, (
            f'Expected two _path_exists calls (parent + target), got '
            f'{len(calls)}: {calls}'
        )
        # User message must be the MISSING-specific one, not the
        # UNRESPONSIVE one (ensures no folding regression).
        assert 'start the trademark server' in result.user_message.lower()
        assert 'antivirus' not in result.user_message.lower()
