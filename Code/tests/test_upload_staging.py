"""Step 12: upload_staging tests (R2-14, R5-3, R5-7, R3-9, F-4, F-8)."""

import os
from pathlib import Path

import pytest

from utils import app_config, upload_staging


@pytest.fixture
def staged_env(tmp_path, monkeypatch):
    unc = tmp_path / "share_unc"  # in tests, both views point to the same dir
    local = tmp_path / "share_local"
    unc.mkdir()
    local.mkdir()
    # Make UNC and local point to the same physical dir so the prefix-swap
    # works in a fake test world.
    # We do this by configuring both with absolute strings; the prefix swap
    # is purely string-based.
    app_config.set_for_tests({
        "role": "client", "version": "1.0.0",
        "staging_unc": str(unc), "staging_local": str(local),
    })
    # Replicate the unc dir to local on every write.  Simpler: monkeypatch
    # _to_unc_path so it always returns the local path during tests.
    def _identity(server_local_path):
        return server_local_path
    monkeypatch.setattr(upload_staging, "_to_unc_path", _identity)

    # Force is_client_mode True regardless of cached config.
    monkeypatch.setattr(upload_staging, "_is_client_mode", lambda: True)
    monkeypatch.setattr(upload_staging, "_get_config", lambda: (str(unc), str(unc)))

    yield unc
    app_config.reset_for_tests()


def test_no_config_returns_none(monkeypatch, tmp_path):
    """Without app_config.json on disk, _get_config() returns None.

    Pre-F-001: this test called ``app_config.reset_for_tests()`` (cache
    clear only) and assumed no config file existed on the developer's
    machine. On any machine that HAS a real app_config.json (e.g. the
    BRAI29 server install), the assertion failed because _get_config
    successfully loaded it. Force a genuine "no config" precondition
    via monkeypatch so the test is environment-independent — same fix
    applied to ``test_file_manager_root.py::test_default_resolves_to_helpers_case_files_dir``
    during F-001.
    """
    monkeypatch.setattr(app_config, 'CONFIG_PATH', tmp_path / 'absent.json')
    app_config.reset_for_tests()
    assert upload_staging._get_config() is None


def test_stage_for_upload_copies_and_marks(staged_env, tmp_path):
    src = tmp_path / "input.xlsx"
    src.write_bytes(b"hello world")

    staged = upload_staging.stage_for_upload(src)
    sp = Path(staged)
    assert sp.exists()
    assert sp.read_bytes() == b"hello world"
    # Lock marker present (R2-14)
    markers = list(sp.parent.glob("*.lock"))
    assert len(markers) == 1


def test_is_already_staged_case_insensitive(staged_env):
    # Lowercase variant of staging root
    p = str(staged_env).upper() + os.sep + "x" + os.sep + "f.xlsx"
    p_lower = p.lower()
    assert upload_staging.is_already_staged(p) is True
    assert upload_staging.is_already_staged(p_lower) is True


def test_already_staged_passes_through(staged_env, tmp_path):
    src = tmp_path / "x.xlsx"
    src.write_bytes(b"data")
    staged = upload_staging.stage_for_upload(src)
    # Re-staging an already-staged path should return it unchanged.
    again = upload_staging.stage_for_upload(staged)
    assert again == staged


def test_cleanup_staged_removes_file_and_marker(staged_env, tmp_path):
    src = tmp_path / "x.xlsx"
    src.write_bytes(b"data")
    staged = upload_staging.stage_for_upload(src)
    sp = Path(staged)
    assert sp.exists()
    upload_staging.cleanup_staged(staged)
    assert not sp.exists()
    assert not sp.parent.exists()


def test_server_mode_passthrough(monkeypatch, tmp_path):
    """In server mode, stage_for_upload returns the original path unchanged."""
    monkeypatch.setattr(upload_staging, "_is_client_mode", lambda: False)
    src = tmp_path / "x.xlsx"
    src.write_bytes(b"data")
    out = upload_staging.stage_for_upload(src)
    assert out == str(src)


def test_cleanup_orphans_skips_fresh_lock(staged_env, tmp_path):
    src = tmp_path / "f.xlsx"
    src.write_bytes(b"data")
    upload_staging.stage_for_upload(src)
    # Fresh lock — should NOT be removed
    removed = upload_staging.cleanup_orphans(max_age_seconds=3600)
    assert removed == 0


def test_cleanup_orphans_removes_stale(staged_env, tmp_path):
    src = tmp_path / "f.xlsx"
    src.write_bytes(b"data")
    staged = upload_staging.stage_for_upload(src)
    sp = Path(staged)
    # Backdate the lock marker
    marker = next(sp.parent.glob("*.lock"))
    old = 0.0
    os.utime(marker, (old, old))
    removed = upload_staging.cleanup_orphans(max_age_seconds=10)
    assert removed == 1


# ── C3 atomic copy: failure leaves no partial at the final name ─────────
def test_copy_with_progress_cleans_partial_on_failure(tmp_path, monkeypatch):
    """If the copy fails between writing bytes and the atomic rename,
    the final destination path must NOT exist and the ``.part`` sibling
    must be cleaned up. Without atomic staging, a torn SMB write would
    leave an apparently-complete file at the final name that the
    orphan sweeper cannot distinguish from a real upload.

    We simulate the mid-flight failure by patching ``os.replace`` —
    this is the last step before the file becomes visible at its
    final name. Any exception raised here must trigger the cleanup
    branch without leaking either the final file or the ``.part``.
    """
    src = tmp_path / "big.bin"
    src.write_bytes(b"A" * 1024)
    dst = tmp_path / "out.bin"

    original_replace = upload_staging.os.replace

    def _replace_fails(a, _dst):
        # Verify the caller did stage at ``.part`` first — this is the
        # property under test, not an incidental side-effect. ``_dst``
        # (the final name) is irrelevant for the assertion; the fact
        # that ``a`` ends in ``.part`` is what proves the atomic
        # pattern is in place.
        assert str(a).endswith(".part"), (
            f"copy did not stage at ``.part`` before promoting: {a}"
        )
        assert Path(a).exists(), "staged ``.part`` missing before rename"
        raise OSError("simulated SMB disconnect during rename")

    monkeypatch.setattr(upload_staging.os, "replace", _replace_fails)
    try:
        with pytest.raises(OSError):
            upload_staging._copy_with_progress(src, dst, progress_callback=None)
    finally:
        monkeypatch.setattr(upload_staging.os, "replace", original_replace)

    assert not dst.exists(), (
        "partial write landed at the final destination — atomic "
        "rename semantics regressed"
    )
    part = dst.with_name(dst.name + ".part")
    assert not part.exists(), (
        "partial ``.part`` file leaked — cleanup path didn't run"
    )


def test_copy_with_progress_success_promotes_atomically(tmp_path):
    """Happy path: a clean copy must land at the final name and leave
    no ``.part`` sibling behind."""
    src = tmp_path / "small.bin"
    src.write_bytes(b"B" * 1024)
    dst = tmp_path / "out.bin"
    upload_staging._copy_with_progress(src, dst, progress_callback=None)
    assert dst.exists() and dst.read_bytes() == b"B" * 1024
    assert not dst.with_name(dst.name + ".part").exists()


# ── H1 UNC timeout wrapper: fast-fail instead of blocking the UI ────────
def test_run_with_timeout_returns_value_on_fast_call():
    """Happy path: the helper must return the underlying result when
    the call finishes within the deadline."""
    from utils import upload_staging as us
    result = us._run_with_timeout(lambda: 42, timeout=1.0, label="fast")
    assert result == 42


def test_run_with_timeout_raises_dedicated_exception_on_hang():
    """When the wrapped call takes longer than the deadline the helper
    must raise ``UNCOperationTimeout`` (not a generic TimeoutError) so
    the UI layer can present a tailored retry dialog. The spawned
    thread eventually unblocks on its own — we only care that the
    caller returns promptly."""
    import time as _t
    from utils import upload_staging as us

    def _hang():
        _t.sleep(2.0)
        return "too late"

    t0 = _t.monotonic()
    with pytest.raises(us.UNCOperationTimeout):
        us._run_with_timeout(_hang, timeout=0.2, label="hang")
    elapsed = _t.monotonic() - t0
    # Must return within ~0.5s — well below the inner 2s sleep. This
    # is what prevents the UI from freezing on an unreachable share.
    assert elapsed < 0.5, (
        f"timeout wrapper blocked for {elapsed:.2f}s — thread-pool "
        f"shutdown likely waited on the hanging worker"
    )


# ── UPLD-01 (2026-04-22) — configurable stage-atomic-promote timeout ────
#
# User-reported incident: a client saw "UNC operation 'stage-atomic-
# promote' did not finish within 10.0s". The timeout was hardcoded and
# could not be tuned per-deployment without a code release. These tests
# pin the new behaviour so a future refactor cannot silently revert to
# a hardcoded value.

def test_stage_promote_timeout_reads_app_config(monkeypatch):
    """Operator raises ``staging_promote_timeout_seconds`` in app_config.json
    and ``_get_stage_promote_timeout`` MUST pick it up. Without this, a
    slow SMB / VPN / AV-scanned deployment has no tuning knob short of
    a code release."""
    from utils import app_config, upload_staging as us

    # Simulate app_config.get returning 60.0 (a realistic raised value).
    def _fake_get(key, default=None):
        if key == "staging_promote_timeout_seconds":
            return 60.0
        return default

    monkeypatch.setattr(app_config, "get", _fake_get)
    assert us._get_stage_promote_timeout() == 60.0


def test_stage_promote_timeout_clamps_low_and_high(monkeypatch):
    """A typo (negative, zero, astronomical) must NOT propagate into
    ``_run_with_timeout``. Out-of-range values clamp to the documented
    ``[_STAGE_PROMOTE_TIMEOUT_MIN_SECONDS,
    _STAGE_PROMOTE_TIMEOUT_MAX_SECONDS]`` window so staging keeps
    working regardless of operator error."""
    from utils import app_config, upload_staging as us

    def _make_fake_get(value):
        def _fake_get(key, default=None):
            if key == "staging_promote_timeout_seconds":
                return value
            return default
        return _fake_get

    # Below min → clamp up.
    monkeypatch.setattr(app_config, "get", _make_fake_get(0.0))
    assert us._get_stage_promote_timeout() == us._STAGE_PROMOTE_TIMEOUT_MIN_SECONDS

    monkeypatch.setattr(app_config, "get", _make_fake_get(-5.0))
    assert us._get_stage_promote_timeout() == us._STAGE_PROMOTE_TIMEOUT_MIN_SECONDS

    # Above max → clamp down.
    monkeypatch.setattr(app_config, "get", _make_fake_get(10_000.0))
    assert us._get_stage_promote_timeout() == us._STAGE_PROMOTE_TIMEOUT_MAX_SECONDS


def test_stage_promote_timeout_falls_back_to_default_on_bad_config(monkeypatch):
    """A non-numeric value, a missing config, or any exception from
    ``app_config.get`` must NOT prevent staging from running — fall
    back to the documented default so the upload path is never bricked
    by a diagnostic knob."""
    from utils import app_config, upload_staging as us

    def _raising_get(key, default=None):  # noqa: ARG001 — signature-compat stub
        raise RuntimeError("simulated app_config read failure")

    monkeypatch.setattr(app_config, "get", _raising_get)
    assert us._get_stage_promote_timeout() == us._STAGE_PROMOTE_TIMEOUT_DEFAULT_SECONDS

    def _string_get(key, default=None):
        if key == "staging_promote_timeout_seconds":
            return "not-a-number"
        return default

    monkeypatch.setattr(app_config, "get", _string_get)
    assert us._get_stage_promote_timeout() == us._STAGE_PROMOTE_TIMEOUT_DEFAULT_SECONDS


# ── UPLD-02 (2026-04-22) — race fix, orphan tracking, SMB internal retry
#
# The UPLD-01 patch above raised a reviewer finding: ``_run_with_timeout``
# does NOT kill the orphan worker thread (docstring line 66). A timeout
# fired DURING ``os.rename`` therefore leaves the orphan free to finish
# the rename AFTER our except-block cleanup ran, leaking a ghost
# ``<uuid>/<uuid>.lock`` directory on the share. These tests pin the
# three mitigations layered on top of UPLD-01:
#
#   Step 1 — grace wait on ``_promotion_done`` + authoritative
#            ``unc_dir.exists()`` check so the decision isn't made on a
#            flag that can flip one instruction after we read it.
#   Step 2 — ``_pending_orphans`` registry + bounded drain at
#            ``stage_for_upload`` entry so ghosts that DO escape Step 1
#            are reaped on the next call instead of waiting 1 h for the
#            server sweeper.
#   Step 3 — ``_smb_op_with_retry`` around ``write_text`` +
#            ``os.rename`` so transient ``ERROR_SHARING_VIOLATION`` from
#            an AV scanner on the freshly-created directory doesn't
#            fail the whole stage on a single stray oplock.


def test_stage_race_promotion_flag_set_late_treated_as_success(staged_env, tmp_path, monkeypatch):  # noqa: ARG001
    """Step 1 — race case A: the closure sets ``_promotion_done`` AFTER
    the timeout fired but BEFORE our grace wait expired. We must observe
    the flag via the grace wait and fall through to the copy phase
    instead of wiping the (now-promoted) directory.

    Simulated by monkey-patching ``_run_with_timeout`` so that it raises
    ``UNCOperationTimeout`` WITHOUT actually running the closure, then
    having the test mark the flag + create ``unc_dir`` before the except
    block reads state.
    """
    from utils import upload_staging as us
    us._reset_pending_orphans_for_tests()

    src = tmp_path / "input.xlsx"
    src.write_bytes(b"hello")

    # Capture the closure Event + unc_dir created inside stage_for_upload,
    # set them, and then raise — simulating "orphan finished just after
    # timeout fired".
    def _raise_but_mark_as_promoted_from_inside(fn, *, timeout, label):  # noqa: ARG001
        if label == "stage-atomic-promote":
            # Run the closure so that _promotion_done and unc_dir are set.
            # This matches "orphan thread completed AFTER timeout fired".
            fn()
            raise us.UNCOperationTimeout("simulated timeout after rename")
        return fn()

    monkeypatch.setattr(us, "_run_with_timeout", _raise_but_mark_as_promoted_from_inside)

    # Must NOT raise; must fall through to copy phase; must produce a
    # staged file that exists on disk.
    staged = us.stage_for_upload(src)
    assert Path(staged).exists()
    assert Path(staged).read_bytes() == b"hello"


def test_stage_race_pure_timeout_registers_orphan(staged_env, tmp_path, monkeypatch):  # noqa: ARG001
    """Step 1 + Step 2 — race case B: timeout fires, grace wait expires
    WITHOUT the flag flipping AND ``unc_dir`` does NOT exist on disk.
    The UUID MUST be registered in ``_pending_orphans`` so a future
    ``stage_for_upload`` call can drain any ghost the still-running
    orphan closure might eventually produce."""
    from utils import upload_staging as us
    us._reset_pending_orphans_for_tests()

    src = tmp_path / "input.xlsx"
    src.write_bytes(b"hello")

    def _raise_without_promoting(fn, *, timeout, label):  # noqa: ARG001
        if label == "stage-atomic-promote":
            raise us.UNCOperationTimeout("simulated rename hung")
        return fn()

    # Speed up the grace wait so the test does not block for 0.5 s.
    monkeypatch.setattr(us, "_PROMOTION_GRACE_SECONDS", 0.01)
    monkeypatch.setattr(us, "_run_with_timeout", _raise_without_promoting)

    with pytest.raises(us.UNCOperationTimeout):
        us.stage_for_upload(src)

    # Exactly one UUID registered.
    with us._pending_orphans_lock:
        assert len(us._pending_orphans) == 1
    us._reset_pending_orphans_for_tests()


def test_stage_entry_drains_previous_pending_orphan(staged_env, tmp_path, monkeypatch):  # noqa: ARG001
    """Step 2 — a ghost ``<uuid>/`` left by a previous timed-out call
    MUST be rmtree'd on the next ``stage_for_upload`` entry. Caller gets
    no visible side effect; the share just stops accumulating ghosts.

    Age-gate note (UPLD-02 follow-up): the drain only touches entries
    older than ``_PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS`` (45 s default)
    so it doesn't race an orphan thread that may still be mid-syscall.
    For this test we set the threshold to 0 so the freshly-registered
    entry is drained immediately — the test is about the drain logic
    itself, not the age-gate (that has its own dedicated tests below).
    """
    from utils import upload_staging as us
    us._reset_pending_orphans_for_tests()
    monkeypatch.setattr(us, "_PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS", 0.0)

    # Plant a ghost directory on the share that looks like a leaked orphan.
    ghost_uuid = "deadbeefdeadbeefdeadbeefdeadbeef"
    ghost_dir = staged_env / ghost_uuid
    ghost_dir.mkdir()
    (ghost_dir / f"{ghost_uuid}.lock").write_text("locked")

    # Register it as a pending orphan so the drain at next-stage-entry
    # picks it up.
    us._register_pending_orphan(ghost_uuid, str(staged_env))

    # Fire a successful stage_for_upload — its entry should drain the
    # planted ghost BEFORE doing its own work.
    src = tmp_path / "fresh.xlsx"
    src.write_bytes(b"fresh bytes")
    staged = us.stage_for_upload(src)

    # New staged file landed.
    assert Path(staged).exists()
    # Ghost gone.
    assert not ghost_dir.exists()
    # Registry is empty after the drain.
    with us._pending_orphans_lock:
        assert len(us._pending_orphans) == 0


def test_pending_orphan_registry_capped(monkeypatch):
    """Step 2 — the registry is FIFO-capped so a pathological Retry loop
    (or a long outage) can never grow the in-memory list without bound.

    UPLD-02 follow-up: entries are now 3-tuples
    ``(uuid_hex, unc_root, registered_monotonic_ts)``. The test unpacks
    the first element only; the timestamp is covered by the age-gate
    tests below.
    """
    from utils import upload_staging as us
    us._reset_pending_orphans_for_tests()
    monkeypatch.setattr(us, "_PENDING_ORPHANS_CAP", 3)

    for i in range(5):
        us._register_pending_orphan(f"uuid-{i}", "\\\\srv\\share")

    with us._pending_orphans_lock:
        assert len(us._pending_orphans) == 3
        # FIFO: oldest entries dropped, newest kept.
        remaining_uuids = [entry[0] for entry in us._pending_orphans]
        assert remaining_uuids == ["uuid-2", "uuid-3", "uuid-4"]
    us._reset_pending_orphans_for_tests()


# ── UPLD-02 hardening round (2026-04-22) — reviewer follow-up tests ─────
#
# Three edge cases the first UPLD-02 pass did not cover:
#   (A) drain-vs-active-orphan race — rmtree must NOT touch state whose
#       orphan thread may still be mid-syscall.
#   (B) partial-promotion detection — ``unc_dir`` can exist without its
#       marker under a network partition; falling through would let the
#       server-side 1 h sweeper reap a user-populated directory.
#   (C) observability — the stage_promote log line needs ``retries`` and
#       ``timeout_hit`` to disambiguate failure modes post-hoc.


def test_drain_skips_young_orphan_entry(monkeypatch):
    """UPLD-02 follow-up (A) — reviewer finding: without an age-gate, the
    drain could rmtree state whose orphan thread is still writing it.
    An entry registered moments ago MUST be left in the registry so
    the next drain cycle (after the OS SMB timeout has definitely
    expired) is the one that touches disk.
    """
    from utils import upload_staging as us
    us._reset_pending_orphans_for_tests()

    # Default threshold is 45 s; a freshly-registered entry (age ~0 ms)
    # must therefore be skipped.
    called: list[tuple[str, str]] = []

    def _spy_drain_one(root, uuid_hex):  # noqa: ARG001
        called.append((str(root), uuid_hex))
        return False

    monkeypatch.setattr(us, "_drain_one_orphan", _spy_drain_one)

    us._register_pending_orphan("young-uuid", "\\\\srv\\share")
    reaped = us._drain_pending_orphans()

    assert reaped == 0
    assert called == [], (
        "drain must NOT invoke _drain_one_orphan on an entry younger "
        "than _PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS — that would race "
        "the orphan thread that might still be mid-syscall"
    )
    # Entry must still be in the registry for the next cycle.
    with us._pending_orphans_lock:
        assert len(us._pending_orphans) == 1
    us._reset_pending_orphans_for_tests()


def test_drain_proceeds_when_orphan_is_old(monkeypatch, tmp_path):
    """UPLD-02 follow-up (A) — an entry older than the age threshold
    MUST be drained and the ghost removed. The Windows SMB redirector
    gives up on hung syscalls after ~30 s, so past our 45 s threshold
    the orphan thread can no longer be mid-syscall.
    """
    from utils import upload_staging as us
    import time as _tm
    us._reset_pending_orphans_for_tests()

    ghost_uuid = "cafef00dcafef00dcafef00dcafef00d"
    ghost_dir = tmp_path / ghost_uuid
    ghost_dir.mkdir()
    (ghost_dir / f"{ghost_uuid}.lock").write_text("locked")

    # Register with a timestamp from the distant past so the age-gate
    # considers it safe to drain.
    faked_registered = _tm.monotonic() - 3600.0
    with us._pending_orphans_lock:
        us._pending_orphans.append(
            (ghost_uuid, str(tmp_path), faked_registered)
        )

    reaped = us._drain_pending_orphans()
    assert reaped == 1
    assert not ghost_dir.exists()
    with us._pending_orphans_lock:
        assert len(us._pending_orphans) == 0


def test_partial_promotion_rejected_not_treated_as_success(staged_env, tmp_path, monkeypatch):  # noqa: ARG001
    """UPLD-02 follow-up (B) — reviewer finding: if ``unc_dir`` appears
    on disk WITHOUT its marker (partial promotion under a network
    partition, or any non-atomic failure of MoveFileEx), we must NOT
    fall through to the copy phase. The unmarked directory would be
    reaped by ``cleanup_orphans`` Category 3 at 1 h TTL — possibly
    WHILE the user is still populating it. Detection here wipes the
    half-state and raises so the caller sees a clean failure instead
    of a lurking data-loss window.
    """
    from utils import upload_staging as us
    us._reset_pending_orphans_for_tests()

    src = tmp_path / "input.xlsx"
    src.write_bytes(b"payload")

    # Speed up the grace wait so the test doesn't block.
    monkeypatch.setattr(us, "_PROMOTION_GRACE_SECONDS", 0.01)

    captured_unc_dir: dict[str, Path] = {}

    def _make_partial_promotion(fn, *, timeout, label):  # noqa: ARG001
        if label != "stage-atomic-promote":
            return fn()
        # Locate the unc_dir the closure was going to produce.
        # staged_env is the UNC root fixture, so the UUID-named dir
        # sits directly under it. We can just scan for the freshly-
        # created .inprogress_ directory that the real closure's
        # mkdir step would have made... but because we're hijacking
        # _run_with_timeout BEFORE the closure runs, we synthesise
        # the partial state ourselves.
        #
        # The closure's local ``unc_dir`` is not reachable from here;
        # we know it is ``staged_env / <new-uuid>``. We scan for the
        # .inprogress_ dir (created immediately before rename) and
        # simulate "rename completed but marker went missing": create
        # the final unc_dir but NO marker inside.
        #
        # Simpler and more deterministic: run the real closure, then
        # delete the marker AFTER promotion but BEFORE raising. This
        # exactly models the network-partition-mid-rename scenario.
        fn()
        # Find the freshly-promoted unc_dir. It's a uuid4-hex name
        # under staged_env that contains a <uuid>.lock marker.
        for sub in staged_env.iterdir():
            if sub.is_dir() and not sub.name.startswith("."):
                marker = sub / f"{sub.name}.lock"
                if marker.exists():
                    captured_unc_dir['path'] = sub
                    marker.unlink()  # simulate partial promotion
                    break
        raise us.UNCOperationTimeout("simulated partial-promotion timeout")

    monkeypatch.setattr(us, "_run_with_timeout", _make_partial_promotion)

    with pytest.raises(us.UNCOperationTimeout):
        us.stage_for_upload(src)

    # The half-state directory must be wiped by the rejection path.
    partial_dir = captured_unc_dir.get('path')
    assert partial_dir is not None, "test scaffolding did not capture unc_dir"
    assert not partial_dir.exists(), (
        "partial-promotion rejection must rmtree the unmarked unc_dir — "
        "leaving it would let cleanup_orphans reap the user's file later"
    )
    # UUID must also be registered for drain-on-next-entry as a belt-
    # and-braces against a late orphan-thread completion.
    with us._pending_orphans_lock:
        assert len(us._pending_orphans) == 1
    us._reset_pending_orphans_for_tests()


def test_stage_promote_log_line_includes_retries_and_timeout_hit(
    staged_env, tmp_path, caplog,  # noqa: ARG001 — staged_env configures the fixture via side-effect
):
    """UPLD-02 follow-up (C) — the observability log line emitted by
    ``stage_for_upload`` on success MUST include ``retries=N`` and
    ``timeout_hit=True|False``. Support teams correlating a user's
    failure report to the stage pipeline depend on these fields to
    distinguish "absorbed transient retry" from "wall-clock timeout".
    """
    from utils import upload_staging as us
    import logging

    us._reset_pending_orphans_for_tests()

    src = tmp_path / "input.xlsx"
    src.write_bytes(b"payload")

    with caplog.at_level(logging.INFO, logger="utils.upload_staging"):
        us.stage_for_upload(src)

    messages = [rec.getMessage() for rec in caplog.records]
    stage_lines = [m for m in messages if m.startswith("stage_promote ")]
    assert stage_lines, (
        "stage_for_upload success path must emit exactly one "
        "'stage_promote ...' INFO line"
    )
    line = stage_lines[-1]
    assert "retries=" in line, (
        f"log line missing 'retries=' field: {line!r}"
    )
    assert "timeout_hit=" in line, (
        f"log line missing 'timeout_hit=' field: {line!r}"
    )
    # Happy path: zero retries, no timeout.
    assert "retries=0" in line
    assert "timeout_hit=False" in line


def test_smb_retry_increments_metrics_counter(monkeypatch):
    """UPLD-02 follow-up (C) — ``_smb_op_with_retry`` must thread the
    retry count into the caller's metrics dict so the stage_promote
    log line can expose ``retries=N`` without every call site having
    to wrap the helper with a manual counter."""
    from utils import upload_staging as us
    import time as _tm
    monkeypatch.setattr(_tm, "sleep", lambda _s: None)

    calls: list[int] = []

    def _flaky():
        calls.append(1)
        if len(calls) < 3:
            raise OSError("transient")
        return "ok"

    metrics: dict = {}
    result = us._smb_op_with_retry(_flaky, label="unit", metrics=metrics)
    assert result == "ok"
    # Two retries fired before success on attempt 3.
    assert metrics.get("retries") == 2


def test_smb_op_with_retry_succeeds_after_transient_failure(monkeypatch):
    """Step 3 — a transient ``PermissionError`` on attempt 1 must NOT
    fail the whole operation. Two attempts that raise followed by a
    success on attempt 3 must return normally.

    Backoff sleeps monkey-patched to zero so the test runs instantly.
    """
    from utils import upload_staging as us

    calls: list[int] = []

    def _flaky():
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(f"AV oplock simulation #{len(calls)}")
        return "ok"

    import time as _tm
    monkeypatch.setattr(_tm, "sleep", lambda _s: None)
    result = us._smb_op_with_retry(_flaky, label="unit-test")
    assert result == "ok"
    assert len(calls) == 3


def test_smb_op_with_retry_reraises_after_attempts_exhausted(monkeypatch):
    """Step 3 — all attempts failing MUST re-raise the last exception
    unchanged. The caller's outer ``isinstance(exc,
    UNCOperationTimeout)`` branch relies on getting the original
    exception class, not a wrapped RuntimeError."""
    from utils import upload_staging as us
    import time as _tm

    monkeypatch.setattr(_tm, "sleep", lambda _s: None)

    def _always_fails():
        raise OSError("SMB share unreachable during scan")

    with pytest.raises(OSError, match="SMB share unreachable"):
        us._smb_op_with_retry(_always_fails, label="unit-test")


def test_smb_op_with_retry_does_not_retry_non_transient(monkeypatch):
    """Step 3 — ``RuntimeError`` (non-OSError) MUST bubble out on the
    first attempt. Only ``(PermissionError, OSError)`` are retryable;
    logical bugs must fail fast so they don't masquerade as transient."""
    from utils import upload_staging as us

    calls: list[int] = []

    def _logical_bug():
        calls.append(1)
        raise RuntimeError("bug: invariant violated")

    with pytest.raises(RuntimeError, match="invariant violated"):
        us._smb_op_with_retry(_logical_bug, label="unit-test")
    assert len(calls) == 1


def test_smb_op_with_retry_fails_fast_on_unc_auth_error(monkeypatch):
    """Issue 5: SMB logon failures are deterministic, not transient."""
    from utils import upload_staging as us

    calls: list[int] = []

    def _auth_failure():
        calls.append(1)
        raise PermissionError("The user name or password is incorrect")

    with pytest.raises(us.UNCAuthenticationError, match="Remember credentials"):
        us._smb_op_with_retry(
            _auth_failure,
            label="unit-test",
            auth_path=r"\\BRAI29\\TMFiles\\_staging",
        )
    assert len(calls) == 1


def test_probe_share_access_wraps_unc_auth_error(monkeypatch):
    """Wizard preflight must surface share-auth failures cleanly."""
    from utils import upload_staging as us

    def _fake_path_exists(_path, *, auth_path=None):
        raise us._wrap_unc_auth_error(
            auth_path or r"\\BRAI29\\TMFiles\\_staging",
            PermissionError("The user name or password is incorrect"),
        )

    monkeypatch.setattr(us, "_path_exists", _fake_path_exists)

    with pytest.raises(us.UNCAuthenticationError, match="Remember credentials"):
        us.probe_share_access(r"\\BRAI29\\TMFiles\\_staging")


def test_stage_for_upload_threads_auth_path_into_copy(staged_env, tmp_path, monkeypatch):  # noqa: ARG001
    """Issue 5: the target-file copy path must inherit the share context."""
    from utils import upload_staging as us

    captured: dict[str, object] = {}

    def _fake_copy(src, dst, progress_callback, *, auth_path=None,
                    marker_path=None, heartbeat_interval_seconds=None):
        # F-011 (audit fix): _copy_with_progress now accepts marker_path
        # + heartbeat_interval_seconds for the lock-marker heartbeat.
        # Test stub must accept the new kwargs to avoid TypeError.
        del progress_callback, marker_path, heartbeat_interval_seconds
        captured["src"] = src
        captured["dst"] = dst
        captured["auth_path"] = auth_path
        Path(dst).write_bytes(Path(src).read_bytes())

    monkeypatch.setattr(us, "_copy_with_progress", _fake_copy)

    src = tmp_path / "input.xlsx"
    src.write_bytes(b"payload")
    us.stage_for_upload(src)

    assert captured.get("auth_path") == staged_env


def test_stage_for_upload_timeout_path_preserves_unc_auth_root_cause(
    staged_env, tmp_path, monkeypatch,
):  # noqa: ARG001
    """The post-timeout promotion probe must not mask share-auth errors."""
    from utils import upload_staging as us

    src = tmp_path / "input.xlsx"
    src.write_bytes(b"payload")

    def _fake_run_with_timeout(fn, *, timeout, label):
        # F-010 (audit fix): the recovery branch now uses
        # ``_path_exists_bounded`` which itself calls
        # ``_run_with_timeout`` with labels like
        # ``promote-check-unc_dir``. We must NOT raise UNCOperationTimeout
        # for those — they should run their underlying probe so the
        # auth-error path can fire. Only the OUTER ``stage-atomic-promote``
        # call (the original simulated timeout) should raise.
        if label == "stage-atomic-promote":
            raise us.UNCOperationTimeout("simulated timeout")
        # For every other call, run fn() so the probe reaches
        # _path_exists which is patched below to raise the auth error.
        return fn()

    def _fake_path_exists(path, *, auth_path=None):
        raise us._wrap_unc_auth_error(
            auth_path or path,
            PermissionError("The user name or password is incorrect"),
        )

    monkeypatch.setattr(us, "_run_with_timeout", _fake_run_with_timeout)
    monkeypatch.setattr(us, "_path_exists", _fake_path_exists)

    with pytest.raises(us.UNCAuthenticationError, match="Remember credentials"):
        us.stage_for_upload(src)


def test_stage_for_upload_uses_configured_timeout(staged_env, tmp_path, monkeypatch):  # noqa: ARG001 — staged_env is a pytest fixture whose side-effects configure the test environment
    """End-to-end: a ``stage_for_upload`` call MUST pass the configured
    timeout (not the hardcoded 10.0) into ``_run_with_timeout``. Without
    this wiring, the operator knob in app_config.json is decorative.
    """
    from utils import upload_staging as us

    # Pretend the operator raised it to 45 seconds for a slow LAN.
    monkeypatch.setattr(us, "_get_stage_promote_timeout", lambda: 45.0)

    captured: dict[str, object] = {}
    real_run_with_timeout = us._run_with_timeout

    def _spy(fn, *, timeout, label):
        # Record only the stage-atomic-promote call; the helper is shared
        # with the copy phase which uses its own fixed timeout.
        if label == "stage-atomic-promote":
            captured["timeout"] = timeout
            captured["label"] = label
        return real_run_with_timeout(fn, timeout=timeout, label=label)

    monkeypatch.setattr(us, "_run_with_timeout", _spy)

    src = tmp_path / "input.xlsx"
    src.write_bytes(b"payload")
    us.stage_for_upload(src)

    assert captured.get("label") == "stage-atomic-promote"
    assert captured.get("timeout") == 45.0, (
        "stage_for_upload must thread the configured timeout into "
        "_run_with_timeout; a hardcoded 10.0 makes the knob decorative"
    )
