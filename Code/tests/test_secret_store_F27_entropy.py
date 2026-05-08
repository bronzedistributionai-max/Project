"""tests/test_secret_store_F27_entropy.py
============================================================================
F-27 (2026-04-19) regression tests for the per-installation entropy file
that hardens DPAPI envelopes.

Pre-fix scenario: ``CryptProtectData`` was called with ``pOptionalEntropy
= None`` AND ``CRYPTPROTECT_LOCAL_MACHINE``. Any local user with read
access to ``app_config.json`` could call ``CryptUnprotectData`` and
recover the bearer token — only DPAPI was the gate, and DPAPI is open
to every local user under LOCAL_MACHINE scope.

Post-fix: a 32-byte random entropy file is generated under ``BASE_DIR``
(inherits the user-only ACL from ``%LOCALAPPDATA%``). The entropy is
passed to ``CryptProtectData`` as ``pOptionalEntropy`` — an attacker
without read access to BASE_DIR cannot decrypt the envelope.

Backward-compat: legacy envelopes (pre-F-27) carry no entropy binding,
so the decrypt path falls back to the no-entropy variant transparently.
"""

from __future__ import annotations

from unittest import mock

import pytest

from utils import secret_store


@pytest.fixture(autouse=True)
def isolated_entropy(tmp_path, monkeypatch):
    """Redirect the entropy file to tmp_path AND clear the module cache.

    Why both: the entropy is cached at module level
    (``_entropy_cache``) — a previous test that created the entropy in
    the real BASE_DIR would poison subsequent tests. We monkeypatch
    ``_entropy_path`` to return a per-test path AND null the cache.

    F-004 FIX (2026-04-22): also null ``_entropy_cache_hash`` so the
    cache-integrity check at the top of ``_get_or_create_entropy`` sees
    a pristine cache and goes down the file-read path cleanly. Without
    this, a prior test that populated the hash would make the current
    test's first call compare a stale hash against the fresh tmp-path
    file → CRITICAL log noise (harmless to the test but noisy).
    """
    test_path = tmp_path / 'entropy_test.bin'
    monkeypatch.setattr(secret_store, '_entropy_path', lambda: test_path)
    secret_store._entropy_cache = None
    secret_store._entropy_cache_hash = None
    yield test_path
    secret_store._entropy_cache = None
    secret_store._entropy_cache_hash = None


def test_F27_entropy_file_created_on_first_call(isolated_entropy):
    """First call to ``_get_or_create_entropy`` must create a 32-byte file."""
    assert not isolated_entropy.exists(), (
        'F-27 test setup: entropy file must not pre-exist.'
    )
    entropy = secret_store._get_or_create_entropy()
    assert entropy is not None
    assert len(entropy) == 32
    assert isolated_entropy.exists()
    assert isolated_entropy.read_bytes() == entropy


def test_F27_entropy_subsequent_calls_return_same_bytes(isolated_entropy):
    """Multiple calls must return the SAME 32 bytes — otherwise every
    encrypt would use a fresh entropy and decrypt would always fail."""
    e1 = secret_store._get_or_create_entropy()
    e2 = secret_store._get_or_create_entropy()
    e3 = secret_store._get_or_create_entropy()
    assert e1 == e2 == e3
    # Still only one file on disk.
    assert isolated_entropy.exists()


def test_F27_entropy_random_per_install(tmp_path, monkeypatch):
    """Two distinct installations (different BASE_DIR) must produce
    DIFFERENT entropy. Otherwise the entropy buys no security benefit
    over a hardcoded constant.

    We simulate by pointing _entropy_path at two distinct paths in
    sequence and clearing the cache between them.
    """
    path_a = tmp_path / 'install_a' / 'entropy.bin'
    path_b = tmp_path / 'install_b' / 'entropy.bin'

    monkeypatch.setattr(secret_store, '_entropy_path', lambda: path_a)
    secret_store._entropy_cache = None
    entropy_a = secret_store._get_or_create_entropy()

    monkeypatch.setattr(secret_store, '_entropy_path', lambda: path_b)
    secret_store._entropy_cache = None
    entropy_b = secret_store._get_or_create_entropy()

    assert entropy_a is not None
    assert entropy_b is not None
    assert entropy_a != entropy_b, (
        'F-27 regressed: two installations produced identical entropy. '
        'Without per-install randomness the entropy is just a fixed '
        'constant the attacker can derive.'
    )


def test_F27_corrupt_entropy_file_returns_none(isolated_entropy):
    """If the entropy file exists but is the wrong size, the helper must
    return None (NOT silently use it as 0/short bytes — that would
    weaken DPAPI to a known weak entropy)."""
    isolated_entropy.parent.mkdir(parents=True, exist_ok=True)
    isolated_entropy.write_bytes(b'too-short')  # 9 bytes, not 32
    secret_store._entropy_cache = None

    result = secret_store._get_or_create_entropy()
    assert result is None, (
        'F-27 regressed: corrupt entropy file silently accepted. '
        'Caller would pass weak/0 bytes to DPAPI — defeats the fix.'
    )


def test_F27_unwritable_path_falls_back_to_none(monkeypatch, isolated_entropy):
    """If the entropy file cannot be written (filesystem ACL, AV block,
    disk full), the helper returns None and the caller falls back to the
    legacy no-entropy DPAPI path. The app must keep working — just without
    the F-27 hardening (logged at WARNING)."""
    # Force write_bytes to raise — simulates disk full / ACL block.
    monkeypatch.setattr(
        type(isolated_entropy), 'write_bytes',
        lambda self, _data: (_ for _ in ()).throw(OSError('simulated disk full')),
    )
    secret_store._entropy_cache = None

    result = secret_store._get_or_create_entropy()
    assert result is None
    # Cache must NOT be poisoned with a partial / failed value.
    assert secret_store._entropy_cache is None


# ── Behavioral integration with encrypt/decrypt (no DPAPI required) ──────
def test_F27_encrypt_passes_entropy_to_dpapi():
    """When DPAPI is mocked, encrypt must pass the entropy bytes as the
    third positional argument to CryptProtectData (the
    ``pOptionalEntropy`` slot in the pywin32 signature).

    Pre-fix: the third arg was ``None`` — which is exactly the bug.
    Post-fix: the entropy bytes are forwarded.
    """
    captured_args: list = []

    class _FakeWin32Crypt:
        @staticmethod
        def CryptProtectData(plaintext, descr, entropy, *_, **__):
            captured_args.append({'descr': descr, 'entropy': entropy})
            return b'fake-blob-bytes'

    fake_module = _FakeWin32Crypt()
    with mock.patch.object(secret_store, '_dpapi_available', return_value=True), \
         mock.patch.dict('sys.modules', {'win32crypt': fake_module}):
        envelope = secret_store.encrypt('test-token')

    assert envelope.startswith('dpapi:'), envelope
    assert len(captured_args) == 1
    call = captured_args[0]

    assert call['descr'] is None, (
        f"F-27 regressed: descriptor leaked again. Got {call['descr']!r}. "
        f'The descriptor is stored UNENCRYPTED in the DPAPI blob — '
        f'descriptors like "TrademarkMonitor bearer token" tell an attacker '
        f'exactly which blob to target.'
    )
    assert call['entropy'] is not None, (
        'F-27 regressed: entropy is None. Without entropy, any local user '
        'can decrypt the bearer token via DPAPI alone (the SS-01 LOCAL_MACHINE '
        'trade-off). The fix MUST forward the per-install entropy.'
    )
    assert len(call['entropy']) == 32


def test_F27_decrypt_falls_back_to_no_entropy_for_legacy_blobs():
    """Backward-compat: a DPAPI envelope written BEFORE F-27 carries no
    entropy binding. ``CryptUnprotectData(blob, entropy, ...)`` will fail
    (entropy mismatch); the fallback ``CryptUnprotectData(blob, None,
    ...)`` must then succeed. Without the fallback, every user upgrading
    from a pre-F-27 install would lose their token.
    """
    legacy_blob = b'fake-legacy-blob-no-entropy'

    class _FakeWin32Crypt:
        @staticmethod
        def CryptUnprotectData(blob, entropy, *_, **__):
            # Simulate: legacy blob — fails when entropy is non-None,
            # succeeds when entropy is None.
            if entropy is not None:
                raise Exception('entropy mismatch (legacy blob)')
            return ('descr', b'recovered-token')

    fake_module = _FakeWin32Crypt()
    import base64 as _b64
    envelope = 'dpapi:' + _b64.b64encode(legacy_blob).decode('ascii')

    with mock.patch.object(secret_store, '_dpapi_available', return_value=True), \
         mock.patch.dict('sys.modules', {'win32crypt': fake_module}):
        result = secret_store.decrypt(envelope)

    assert result == 'recovered-token', (
        'F-27 regressed: legacy DPAPI envelope (no entropy binding) failed '
        'to decrypt. The fallback ``CryptUnprotectData(blob, None, ...)`` '
        'must run when the entropy variant fails — otherwise users '
        'upgrading from a pre-F-27 install lose their token on first '
        'launch.'
    )


def test_F27_patch_cache_invalidates_on_file_tamper(isolated_entropy, caplog):
    """F-27 patch (2026-04-19): if the entropy file changes on disk
    AFTER first read (manual edit, restore from backup, ransomware),
    the module-level cache must invalidate so subsequent encrypts use
    the on-disk value — not a stale in-memory copy that would silently
    decrypt against a key that no longer matches.
    """
    import logging

    # First call — populates cache + hash.
    e1 = secret_store._get_or_create_entropy()
    assert e1 is not None
    assert secret_store._entropy_cache_hash is not None

    # Mutate the file on disk to simulate tampering / restore.
    tampered = b'X' * 32
    isolated_entropy.write_bytes(tampered)

    # Second call — cache integrity check must fire CRITICAL + reload.
    with caplog.at_level(logging.CRITICAL):
        e2 = secret_store._get_or_create_entropy()

    assert e2 == tampered, (
        'F-27 patch regressed: cache returned stale value after on-disk '
        'tamper. New encrypts would bind to the in-memory key but new '
        'decrypts would expect the on-disk key — silent decrypt failure.'
    )
    crit_msgs = [r.message for r in caplog.records if r.levelno == logging.CRITICAL]
    assert any('tampering' in m.lower() or 'changed' in m.lower() for m in crit_msgs), (
        f'F-27 patch regressed: tamper not surfaced as CRITICAL. '
        f'Captured: {crit_msgs}'
    )


def test_F27_patch_permission_helper_exists():
    """F-27 patch (2026-04-19): visibility check on entropy-file
    permissions. Must be a module-level callable so any future caller
    (audit script, diagnostic dialog) can invoke it directly.
    """
    assert hasattr(secret_store, '_warn_if_entropy_permissions_loose')
    assert callable(secret_store._warn_if_entropy_permissions_loose)


def test_F27_decrypt_succeeds_with_entropy_for_new_blobs():
    """A blob encrypted WITH entropy must decrypt successfully on the
    same machine (same entropy file) — the round-trip case."""
    entropy_bytes = secret_store._get_or_create_entropy()
    assert entropy_bytes is not None

    class _FakeWin32Crypt:
        last_blob_entropy = None

        @staticmethod
        def CryptProtectData(plaintext, descr, entropy, *_, **__):
            _FakeWin32Crypt.last_blob_entropy = entropy
            # Real DPAPI returns opaque bytes; we just echo plaintext for the test.
            return b'enc:' + plaintext

        @staticmethod
        def CryptUnprotectData(blob, entropy, *_, **__):
            # Match-or-fail: simulate DPAPI integrity check.
            if entropy != _FakeWin32Crypt.last_blob_entropy:
                raise Exception('entropy mismatch')
            assert blob.startswith(b'enc:')
            return ('', blob[len(b'enc:'):])

    fake_module = _FakeWin32Crypt()
    with mock.patch.object(secret_store, '_dpapi_available', return_value=True), \
         mock.patch.dict('sys.modules', {'win32crypt': fake_module}):
        envelope = secret_store.encrypt('round-trip-token')
        recovered = secret_store.decrypt(envelope)

    assert recovered == 'round-trip-token'


# ─── F-004 (2026-04-22) — first-time entropy creation race ────────────────
#
# Pre-fix scenario: two threads enter ``_get_or_create_entropy`` with the
# entropy file MISSING. Each thread calls ``secrets.token_bytes(32)`` and
# gets DIFFERENT bytes. Both write the same shared tmp filename and both
# ``os.replace`` it over the final path — the last writer wins on disk.
# Each thread then unconditionally caches + returns ITS OWN generated
# bytes. The thread that lost the ``os.replace`` race returns bytes that
# DO NOT match the on-disk file. Its caller encrypts with those bytes,
# the envelope is persisted, and the next decrypt (which re-reads the
# file) cannot recover the token. The advertised "thread-safe via
# single-write semantics" was a false promise.
#
# Post-fix: the entire function body is wrapped in ``_entropy_lock``. The
# second thread waits until the first has populated the cache + file,
# then observes the cache and returns the same bytes. A post-``os.replace``
# read-back also verifies disk == memory as belt-and-braces against AV /
# filter-driver corruption.


def test_F004_concurrent_first_call_returns_identical_bytes_matching_disk(
    isolated_entropy, monkeypatch,
):
    """The load-bearing invariant. Two threads racing the first call
    MUST both receive IDENTICAL bytes AND those bytes MUST equal the
    on-disk file. Anything else leaves some caller's envelope
    undecryptable.

    We monkeypatch ``secrets.token_bytes`` to return DIFFERENT bytes per
    call — so if the race allowed both threads through the generate
    path, each would return its own distinct value and the assertion
    below would fail. Pre-fix this test would fail; post-fix the second
    thread observes the populated cache and returns the first thread's
    bytes.
    """
    import threading

    assert not isolated_entropy.exists(), (
        'F-004 test setup: entropy file must not pre-exist.'
    )

    call_count = [0]
    call_lock = threading.Lock()
    real_token_bytes = secret_store.secrets.token_bytes
    entropy_bytes_len = secret_store._ENTROPY_BYTES

    def _fake_token_bytes(n):
        # Only intercept the 32-byte ENTROPY generation. The 4-byte
        # calls that ``secrets.token_hex`` issues internally for the
        # per-call unique tmp suffix must fall through to the real
        # implementation — otherwise two threads both generating tmp
        # suffixes would collide on the same deterministic hex and
        # the test would measure THAT race instead of the entropy
        # race we care about.
        if n != entropy_bytes_len:
            return real_token_bytes(n)
        # Deterministic per-call: sequence 1, 2, 3, ... so concurrent
        # generate-paths produce VISIBLY different output even under
        # low-res clock timing. The counter lock is only to avoid a
        # second-order race in the MOCK itself — it has nothing to do
        # with _entropy_lock under test.
        with call_lock:
            call_count[0] += 1
            return bytes([call_count[0]] * n)

    monkeypatch.setattr(secret_store.secrets, 'token_bytes', _fake_token_bytes)

    # Barrier forces both threads to enter the function at roughly the
    # same instant — the worst case for the pre-fix race.
    barrier = threading.Barrier(2)
    results: list[bytes | None] = [None, None]
    errors: list[BaseException | None] = [None, None]

    def worker(idx: int) -> None:
        try:
            barrier.wait(timeout=5.0)
            results[idx] = secret_store._get_or_create_entropy()
        except BaseException as exc:
            errors[idx] = exc

    t1 = threading.Thread(target=worker, args=(0,))
    t2 = threading.Thread(target=worker, args=(1,))
    t1.start()
    t2.start()
    t1.join(timeout=10.0)
    t2.join(timeout=10.0)

    assert errors[0] is None and errors[1] is None, (
        f'worker exceptions: {errors!r}'
    )
    assert results[0] is not None and results[1] is not None
    # Core invariant — pre-fix this is exactly what fails.
    assert results[0] == results[1], (
        f'F-004 regression: threads returned DIFFERENT entropy bytes. '
        f'Thread A got {results[0]!r}, thread B got {results[1]!r}. '
        f'Pre-fix, the losing thread keeps bytes that never land on '
        f'disk → its caller encrypts with orphan entropy → future '
        f'decrypts fail.'
    )
    # Returned bytes must match what will be read from disk on the
    # NEXT call — otherwise the cache is a liar.
    assert isolated_entropy.exists()
    on_disk = isolated_entropy.read_bytes()
    assert on_disk == results[0], (
        f'F-004 regression: returned bytes do not match on-disk file. '
        f'Caller encrypts with {results[0]!r} but later decrypts will '
        f'read {on_disk!r} from disk → CryptUnprotectData fails.'
    )
    # The winning thread generated once; the other saw the cache.
    # Exactly ONE token_bytes call proves the lock properly short-
    # circuited the second thread — anything more means both threads
    # independently generated.
    assert call_count[0] == 1, (
        f'F-004 regression: expected exactly 1 token_bytes call (one '
        f'thread generates under the lock, the other finds cache '
        f'populated), got {call_count[0]}. The lock is not serialising '
        f'the critical section.'
    )


def test_F004_unique_tmp_filename_per_call(isolated_entropy, monkeypatch):
    """Defence-in-depth: the tmp filename now carries a per-call unique
    suffix so two concurrent writes cannot fight over the SAME tmp
    path even if a regression drops the lock. Pre-fix it was always
    ``.secret_entropy.bin.tmp`` — shared.

    We capture the tmp path used during a single call and assert it
    does NOT equal the simple pre-fix name. The test is structural
    (it does not exercise concurrent writes) because the per-call
    uniqueness is the invariant we care about; the concurrent-
    correctness is covered by the race test above.
    """
    captured_tmp: list[str] = []
    real_write_bytes = type(isolated_entropy).write_bytes

    def _spy_write_bytes(self, data):
        captured_tmp.append(str(self))
        return real_write_bytes(self, data)

    monkeypatch.setattr(type(isolated_entropy), 'write_bytes', _spy_write_bytes)

    entropy = secret_store._get_or_create_entropy()
    assert entropy is not None
    # The tmp filename written is the ONE captured call (the final
    # ``os.replace`` does not go through write_bytes).
    assert len(captured_tmp) == 1
    tmp_used = captured_tmp[0]
    # Pre-fix suffix was exactly ``.tmp`` — post-fix it includes a hex
    # disambiguator so two concurrent writes cannot collide.
    assert tmp_used != str(isolated_entropy) + '.tmp', (
        f'F-004 regression: tmp path is the static pre-fix name {tmp_used!r}. '
        f'Two concurrent writes would race on the same tmp file.'
    )
    # Still ends with some ``.tmp.<hex>`` shape so the write-then-
    # replace pattern is preserved.
    assert '.tmp.' in tmp_used, (
        f'tmp filename missing the ``.tmp.`` marker: {tmp_used!r}'
    )


def test_F004_post_replace_readback_catches_disk_divergence(
    isolated_entropy, monkeypatch, caplog,
):
    """Defence-in-depth: after ``os.replace``, the function reads the
    file back and compares to the in-memory bytes. If they differ (AV
    filter driver, unusual filter stack), the function trusts DISK —
    because future decrypts will see the disk bytes, the cached value
    MUST match them or decrypt breaks.

    We simulate divergence by patching ``Path.read_bytes`` to return
    a sentinel different from the generated bytes only for the post-
    replace read-back call. The function must then bind the cache to
    the sentinel and log CRITICAL.
    """
    import logging
    generated_bytes = [b'\x11' * 32]

    monkeypatch.setattr(
        secret_store.secrets, 'token_bytes',
        lambda n: generated_bytes[0],
    )

    # Sentinel bytes that simulate "disk content after replace".
    tamper_bytes = b'\x22' * 32
    real_read_bytes = type(isolated_entropy).read_bytes
    read_call_count = [0]

    def _spy_read_bytes(self):
        # Only swap the FIRST read that hits the real entropy path
        # (the post-replace verification). Subsequent reads return
        # whatever is actually on disk so the cache-integrity check
        # stays coherent.
        read_call_count[0] += 1
        if read_call_count[0] == 1 and str(self) == str(isolated_entropy):
            return tamper_bytes
        return real_read_bytes(self)

    monkeypatch.setattr(type(isolated_entropy), 'read_bytes', _spy_read_bytes)

    with caplog.at_level(logging.CRITICAL, logger='utils.secret_store'):
        result = secret_store._get_or_create_entropy()

    # Trust disk: returned bytes must be the tamper_bytes (what disk
    # holds), NOT the generated bytes (what we originally wrote).
    assert result == tamper_bytes, (
        f'F-004 regression: post-replace divergence detected but the '
        f'function trusted memory instead of disk. Future decrypts '
        f'will read {tamper_bytes!r} from disk and fail against cache '
        f'bound to {generated_bytes[0]!r}.'
    )
    # CRITICAL log emitted so an operator auditing logs can see the
    # AV / filter-driver interference.
    critical_msgs = [
        r.getMessage() for r in caplog.records
        if r.levelno >= logging.CRITICAL
    ]
    assert any('post-replace mismatch' in m for m in critical_msgs), (
        f'F-004 regression: silent divergence. Expected a CRITICAL log '
        f'about post-replace mismatch; got: {critical_msgs!r}'
    )
