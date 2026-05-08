"""tests/test_app_config_F29_update_atomic.py
============================================================================
F-29 (2026-04-19) regression tests for ``app_config.update_atomic`` and the
TLS-cert path persistence flow that it now backs.

Pre-fix scenario (from GLOBAL_STATE_AUDIT_rpc_app.md, Pre-F29 reading):

  1. Thread A: ``app_config.save({..., "scheduler_check_interval": 30})``
     → atomic disk write + ``_config`` cache update.
  2. Thread B: ``tls_cert.ensure_self_signed_cert()`` → bypassed
     ``app_config.save`` to avoid SRV-10 (DPAPI re-encryption under the
     wrong identity), reading the JSON directly with NO lock.

  If A's write landed between B's read and B's write, B's blind
  rewrite stamped over A's update with the pre-A snapshot — A's
  setting was silently lost.

Post-fix invariants this file pins down:

  * ``update_atomic`` runs the read-merge-write under ``_config_lock``.
  * ``skip_token_reencrypt=True`` (the default) preserves the on-disk
    token blob byte-for-byte — SRV-10 invariant intact.
  * ``skip_token_reencrypt=False`` re-encrypts a plaintext token via
    ``secret_store.encrypt`` (same rules as ``save()``).
  * Cache invalidation: post-update, ``get()`` re-reads the new value
    from disk.
  * Concurrent ``save()`` + ``update_atomic()`` never lose either
    side's contribution (the linearization order picks one ordering,
    but every key written by EITHER call is present in the final file).
  * ``tls_cert.ensure_self_signed_cert`` integration: writes TLS keys
    while preserving the encrypted token AND merges with concurrent
    save() instead of overwriting it.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from unittest import mock

import pytest

from utils import app_config


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path, monkeypatch):
    """Redirect CONFIG_PATH + clear cache for every test in this file."""
    cfg_path = tmp_path / 'app_config.json'
    monkeypatch.setattr(app_config, 'CONFIG_PATH', cfg_path)
    app_config.invalidate_cache()
    yield cfg_path
    app_config.invalidate_cache()


def _seed(cfg_path: Path, payload: dict) -> None:
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(payload, indent=2), encoding='utf-8')


# ────────────────────────────────────────────────────────────────────────
# 1. Token preservation (SRV-10 invariant)
# ────────────────────────────────────────────────────────────────────────
def test_update_atomic_preserves_encrypted_token_byte_for_byte(_isolated_config):
    """``skip_token_reencrypt=True`` MUST NOT touch the on-disk token blob.

    SRV-10: a service-account run that cannot decrypt the interactive
    admin's DPAPI envelope must not re-encrypt under its own identity.
    This test pins down that the bytes are preserved exactly — not
    "decrypted then re-encrypted to an equivalent envelope" (which
    would still break the original identity).
    """
    cfg_path = _isolated_config
    sentinel_token = 'dpapi:THIS_IS_AN_OPAQUE_BLOB_FROM_ANOTHER_USER=='
    _seed(cfg_path, {
        'role': 'server',
        'version': '1.0.0',
        'token': sentinel_token,
        'bind_host': '0.0.0.0',
        'bind_port': 8765,
    })

    app_config.update_atomic(
        {'tls_cert_path': '/x/cert.crt', 'tls_key_path': '/x/key.key'},
        skip_token_reencrypt=True,
    )

    on_disk = json.loads(cfg_path.read_text(encoding='utf-8'))
    assert on_disk['token'] == sentinel_token, \
        'F-29/SRV-10 broken: token blob mutated despite skip_token_reencrypt=True'
    assert on_disk['tls_cert_path'] == '/x/cert.crt'
    assert on_disk['tls_key_path'] == '/x/key.key'


def test_update_atomic_ignores_token_in_updates_when_skip_reencrypt(_isolated_config):
    """Even if caller mistakenly passes 'token' in updates, SRV-10 wins."""
    cfg_path = _isolated_config
    original = 'dpapi:original_blob'
    _seed(cfg_path, {'role': 'standalone', 'version': '1.0.0', 'token': original})

    app_config.update_atomic(
        {'token': 'attacker_supplied_plaintext', 'tls_fingerprint': 'abc'},
        skip_token_reencrypt=True,
    )

    on_disk = json.loads(cfg_path.read_text(encoding='utf-8'))
    assert on_disk['token'] == original, \
        'skip_token_reencrypt=True must override any token in updates'


# ────────────────────────────────────────────────────────────────────────
# 2. Re-encrypt path (token rotation under same identity)
# ────────────────────────────────────────────────────────────────────────
def test_update_atomic_reencrypts_plaintext_token_when_opted_in(_isolated_config, monkeypatch):
    """skip_token_reencrypt=False re-encrypts a plaintext token via secret_store."""
    cfg_path = _isolated_config
    _seed(cfg_path, {'role': 'standalone', 'version': '1.0.0'})

    from utils import secret_store
    monkeypatch.setattr(
        secret_store, 'is_encrypted',
        lambda v: isinstance(v, str) and v.startswith('dpapi:')
    )
    monkeypatch.setattr(
        secret_store, 'encrypt',
        lambda v: f'dpapi:ENCRYPTED({v})'
    )

    app_config.update_atomic(
        {'token': 'plaintext_new_token_value_with_at_least_32_chars'},
        skip_token_reencrypt=False,
    )

    on_disk = json.loads(cfg_path.read_text(encoding='utf-8'))
    assert on_disk['token'].startswith('dpapi:ENCRYPTED('), \
        'plaintext token should have been re-encrypted'


def test_update_atomic_passes_through_already_encrypted_token(_isolated_config, monkeypatch):
    """skip_token_reencrypt=False does NOT re-wrap an already-encrypted blob."""
    cfg_path = _isolated_config
    _seed(cfg_path, {'role': 'standalone', 'version': '1.0.0'})

    from utils import secret_store
    monkeypatch.setattr(
        secret_store, 'is_encrypted',
        lambda v: isinstance(v, str) and v.startswith('dpapi:')
    )
    encrypt_called = []
    def _spy_encrypt(v):
        encrypt_called.append(v)
        return 'should_not_happen'
    monkeypatch.setattr(secret_store, 'encrypt', _spy_encrypt)

    app_config.update_atomic(
        {'token': 'dpapi:already_wrapped'},
        skip_token_reencrypt=False,
    )

    assert encrypt_called == [], \
        'is_encrypted() should short-circuit re-encryption'
    on_disk = json.loads(cfg_path.read_text(encoding='utf-8'))
    assert on_disk['token'] == 'dpapi:already_wrapped'


# ────────────────────────────────────────────────────────────────────────
# 3. Cache invalidation
# ────────────────────────────────────────────────────────────────────────
def test_update_atomic_invalidates_cache_so_next_get_reads_disk(_isolated_config):
    """A get() after update_atomic must observe the new value (not the cache)."""
    cfg_path = _isolated_config
    _seed(cfg_path, {
        'role': 'standalone', 'version': '1.0.0', 'rpc_log_level': 'warning',
    })
    # Prime the cache.
    assert app_config.get('rpc_log_level') == 'warning'

    app_config.update_atomic({'rpc_log_level': 'debug'})

    assert app_config.get('rpc_log_level') == 'debug', \
        'F-29: cache not invalidated after update_atomic'


def test_update_atomic_with_explicit_path_does_not_touch_cache(tmp_path):
    """Passing path= writes that file but leaves the canonical cache alone."""
    canonical = tmp_path / 'canonical.json'
    other = tmp_path / 'other.json'
    canonical.write_text(json.dumps({
        'role': 'standalone', 'version': '1.0.0', 'rpc_log_level': 'warning',
    }), encoding='utf-8')

    with mock.patch.object(app_config, 'CONFIG_PATH', canonical):
        app_config.invalidate_cache()
        assert app_config.get('rpc_log_level') == 'warning'  # primes cache

        app_config.update_atomic({'rpc_log_level': 'debug'}, path=other)

        # Canonical cache untouched — still 'warning'.
        assert app_config._config is not None
        assert app_config._config['rpc_log_level'] == 'warning'
        # Other file written.
        assert json.loads(other.read_text(encoding='utf-8'))['rpc_log_level'] == 'debug'


# ────────────────────────────────────────────────────────────────────────
# 4. Missing / malformed file fallback
# ────────────────────────────────────────────────────────────────────────
def test_update_atomic_starts_from_empty_when_file_missing(_isolated_config):
    """No existing file → write a fresh dict containing only the updates."""
    cfg_path = _isolated_config
    assert not cfg_path.exists()

    app_config.update_atomic({'tls_cert_path': '/x/cert.crt'})

    on_disk = json.loads(cfg_path.read_text(encoding='utf-8'))
    assert on_disk == {'tls_cert_path': '/x/cert.crt'}


def test_update_atomic_refuses_to_overwrite_malformed_existing_file(_isolated_config):
    """F-002 (2026-04-24): pre-fix this path caught the parse
    failure and silently wrote a fresh partial dict, overwriting the
    malformed config. That turned a recoverable operator problem
    (fix the JSON) into on-disk config loss (role / token / host
    gone). Post-fix ``update_atomic`` raises ``ConfigError`` and
    leaves the original malformed content untouched."""
    cfg_path = _isolated_config
    malformed = 'this is { not json'
    cfg_path.write_text(malformed, encoding='utf-8')

    with pytest.raises(app_config.ConfigError):
        app_config.update_atomic({'tls_fingerprint': 'abc123'})

    # Original content preserved byte-for-byte for operator repair.
    assert cfg_path.read_text(encoding='utf-8') == malformed


# ────────────────────────────────────────────────────────────────────────
# 5. F-29 ROOT SCENARIO: read-after-save race
# ────────────────────────────────────────────────────────────────────────
def test_update_atomic_after_save_preserves_save_value_via_lock(
    _isolated_config, monkeypatch,
):
    """The exact F-29 sequence from GLOBAL_STATE_AUDIT_rpc_app.md.

    OLD code (tls_cert direct file write, no lock):
      1. Thread A: app_config.save({'scheduler_check_interval': 30})
         → on-disk file updated.
      2. Thread B (tls_cert): had read the JSON BEFORE A's save (no
         lock), so B's local snapshot is the pre-A version. B then
         writes that stale snapshot + TLS keys, stomping A's update.
         → 'scheduler_check_interval' = 30 is silently LOST.

    NEW code (tls_cert routes through update_atomic):
      1. Thread A: save() lands.
      2. Thread B: update_atomic acquires _config_lock, then reads the
         disk snapshot. Because save() also acquires the same lock for
         its write, B's read is guaranteed to see A's update. B merges
         TLS keys onto the post-A snapshot and writes.
         → both 'scheduler_check_interval' and TLS keys are preserved.

    This test pins down the merge semantic that closes the F-29 race.
    """
    cfg_path = _isolated_config
    _seed(cfg_path, {
        'role': 'standalone', 'version': '1.0.0',
        'token': 'dpapi:original_token',
    })

    from utils import secret_store
    monkeypatch.setattr(
        secret_store, 'is_encrypted',
        lambda v: isinstance(v, str) and v.startswith('dpapi:')
    )

    # Step 1 — A's save lands first.
    app_config.save({
        'role': 'standalone',
        'version': '1.0.0',
        'token': 'dpapi:original_token',
        'scheduler_check_interval': 30,
    })

    # Step 2 — B's TLS persist runs after.
    app_config.update_atomic(
        {'tls_cert_path': '/x/cert.crt',
         'tls_key_path': '/x/key.key',
         'tls_fingerprint': 'fp_xyz'},
        skip_token_reencrypt=True,
    )

    final = json.loads(cfg_path.read_text(encoding='utf-8'))
    assert final.get('scheduler_check_interval') == 30, \
        'F-29 lost-update: save() value disappeared after later update_atomic'
    assert final.get('tls_cert_path') == '/x/cert.crt'
    assert final.get('tls_fingerprint') == 'fp_xyz'
    assert final.get('token') == 'dpapi:original_token'


def test_update_atomic_under_concurrent_pressure_never_corrupts_or_drops_own_keys(
    _isolated_config,
):
    """Many parallel update_atomic calls must be linearizable — no torn writes,
    no lost merges among themselves.

    Each call writes a unique key. After all calls finish, every key
    must be present (no caller's contribution dropped via a torn
    read-merge-write).
    """
    cfg_path = _isolated_config
    _seed(cfg_path, {'role': 'standalone', 'version': '1.0.0'})

    N_THREADS = 8
    KEYS_PER_THREAD = 25
    barrier = threading.Barrier(N_THREADS)
    errors: list[str] = []

    def writer(tid: int):
        try:
            barrier.wait()
            for i in range(KEYS_PER_THREAD):
                app_config.update_atomic({f'k_{tid}_{i}': f'v_{tid}_{i}'})
        except Exception as exc:
            errors.append(f't{tid}: {exc}')

    threads = [threading.Thread(target=writer, args=(t,)) for t in range(N_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert not any(t.is_alive() for t in threads), 'writer hung'
    assert not errors, f'writer errors: {errors}'

    final = json.loads(cfg_path.read_text(encoding='utf-8'))
    for tid in range(N_THREADS):
        for i in range(KEYS_PER_THREAD):
            key = f'k_{tid}_{i}'
            assert final.get(key) == f'v_{tid}_{i}', \
                f'lost merge: {key} missing — torn read-merge-write under lock'


# ────────────────────────────────────────────────────────────────────────
# 6. tls_cert.ensure_self_signed_cert integration
# ────────────────────────────────────────────────────────────────────────
def test_tls_cert_persistence_uses_update_atomic_and_preserves_concurrent_save(
    _isolated_config, monkeypatch, tmp_path,
):
    """tls_cert.ensure_self_signed_cert must route through update_atomic.

    F-29 sequence:
      1. ensure_self_signed_cert generates a cert.
      2. WHILE persistence runs, an "interleaved" save() lands inside
         update_atomic just before its read+merge+write.
      3. update_atomic's read-under-lock sees the save's keys and
         merges TLS keys onto them.
      4. Final config has the save's keys AND the TLS keys, with the
         encrypted token blob preserved byte-for-byte (SRV-10).

    The OLD direct-write code (read JSON outside any lock, then blind
    rewrite) lost the save's update. This test pins down that the new
    code preserves it via the update_atomic lock-ordered merge.
    """
    cfg_path = _isolated_config
    _seed(cfg_path, {
        'role': 'server', 'version': '1.0.0',
        'token': 'dpapi:opaque_token_blob',
        'bind_host': '127.0.0.1', 'bind_port': 8765,
        'tls_auto_generate': True,
    })

    from utils import secret_store
    monkeypatch.setattr(
        secret_store, 'is_encrypted',
        lambda v: isinstance(v, str) and v.startswith('dpapi:')
    )

    real_update_atomic = app_config.update_atomic
    save_landed = threading.Event()

    def _interleaved_update_atomic(updates, *, skip_token_reencrypt=True, path=None):
        # Simulate a settings save that lands JUST before tls_cert
        # would have done its own read. The lock ensures save()
        # completes before update_atomic's read sees the disk state.
        app_config.save({
            'role': 'server', 'version': '1.0.0',
            'token': 'dpapi:opaque_token_blob',
            'bind_host': '127.0.0.1', 'bind_port': 8765,
            'tls_auto_generate': True,
            'scheduler_check_interval': 99,
        })
        save_landed.set()
        return real_update_atomic(
            updates,
            skip_token_reencrypt=skip_token_reencrypt,
            path=path,
        )

    monkeypatch.setattr(app_config, 'update_atomic', _interleaved_update_atomic)

    from utils import tls_cert
    fake_cert = tmp_path / 'server.crt'
    fake_key = tmp_path / 'server.key'
    fake_cert.write_bytes(b'-----BEGIN CERTIFICATE-----\nFAKE\n-----END CERTIFICATE-----\n')
    fake_key.write_bytes(b'-----BEGIN PRIVATE KEY-----\nFAKE\n-----END PRIVATE KEY-----\n')

    monkeypatch.setattr(tls_cert, 'is_available', lambda: True)
    monkeypatch.setattr(tls_cert, '_default_tls_dir', lambda: tmp_path)
    monkeypatch.setattr(tls_cert, '_generate_cert_and_key',
                        lambda out_dir, advertise_host: (fake_cert, fake_key))
    monkeypatch.setattr(tls_cert, 'certificate_fingerprint',
                        lambda p: 'cert_fp_deadbeef')

    result = tls_cert.ensure_self_signed_cert(advertise_host='localhost')
    assert result is not None, 'cert generation should succeed'

    assert save_landed.is_set(), 'interleaved save must have run'

    final = json.loads(cfg_path.read_text(encoding='utf-8'))
    assert final.get('scheduler_check_interval') == 99, \
        'F-29 regression: interleaved save lost by tls_cert persistence'
    assert final.get('tls_cert_path') == str(fake_cert), \
        'tls_cert path not persisted'
    assert final.get('tls_fingerprint') == 'cert_fp_deadbeef'
    # SRV-10 still intact: token byte-for-byte (no DPAPI roundtrip).
    assert final.get('token') == 'dpapi:opaque_token_blob'


# ────────────────────────────────────────────────────────────────────────
# 7. F-29 ATOMICITY INVARIANTS (I1, I2, I5 from update_atomic docstring)
# ────────────────────────────────────────────────────────────────────────
def test_F29_invariant_I5_write_text_failure_leaves_target_and_cache_unchanged(
    _isolated_config, monkeypatch,
):
    """Invariant I5: if ``tmp.write_text`` raises (disk full, permission
    denied), the target file is unchanged AND the in-memory cache is
    unchanged. No partial state leaks to subsequent readers.
    """
    cfg_path = _isolated_config
    # No token field — this test is about the atomicity invariant,
    # not the DPAPI re-encrypt path; load() would otherwise try to
    # decrypt a fake "dpapi:..." string and raise on hosts without
    # win32crypt.
    original_payload = {
        'role': 'standalone', 'version': '1.0.0',
        'rpc_log_level': 'warning',
    }
    _seed(cfg_path, original_payload)
    # Prime the cache so we can assert it stayed intact.
    assert app_config.get('rpc_log_level') == 'warning'
    cached_before = dict(app_config._config) if app_config._config else {}

    # Snapshot the on-disk bytes so we can compare them byte-for-byte.
    bytes_before = cfg_path.read_bytes()

    # Inject a write_text that raises mid-write. We can't monkeypatch
    # Path.write_text directly (it's a method on a C-defined class), so
    # we patch the json.dumps call inside update_atomic to raise, which
    # short-circuits BEFORE the tmp_path.write_text — same observable
    # invariant (no target mutation, no cache mutation, raise propagated).
    real_dumps = json.dumps
    call_count = {'n': 0}

    def _failing_dumps(obj, *args, **kwargs):
        call_count['n'] += 1
        if call_count['n'] == 1:
            # First call (inside update_atomic): explode.
            raise OSError('simulated disk full mid-write')
        return real_dumps(obj, *args, **kwargs)

    monkeypatch.setattr('utils.app_config.json.dumps', _failing_dumps)

    with pytest.raises(OSError, match='simulated disk full'):
        app_config.update_atomic({'rpc_log_level': 'debug'})

    # I5: target file unchanged.
    assert cfg_path.read_bytes() == bytes_before, \
        'F-29 I5 violated: target file mutated after failed write'
    # I5 + I2: cache unchanged (still pointing at the old config).
    assert app_config._config == cached_before, \
        'F-29 I2/I5 violated: cache was invalidated despite write failure'


def test_F29_invariant_I5_replace_failure_leaves_target_and_cache_unchanged(
    _isolated_config, monkeypatch,
):
    """Invariant I5 — same property as above but the failure point is
    ``os.replace`` (e.g. target file locked by another process on
    Windows). Tmp file may exist but target + cache stay clean.
    """
    cfg_path = _isolated_config
    _seed(cfg_path, {
        'role': 'standalone', 'version': '1.0.0',
        'rpc_log_level': 'warning',
    })
    app_config.get('rpc_log_level')  # prime cache
    cached_before = dict(app_config._config)
    bytes_before = cfg_path.read_bytes()

    def _failing_replace(src, dst):
        raise PermissionError('simulated target locked by another process')

    monkeypatch.setattr('utils.app_config.os.replace', _failing_replace)

    with pytest.raises(PermissionError, match='target locked'):
        app_config.update_atomic({'rpc_log_level': 'debug'})

    assert cfg_path.read_bytes() == bytes_before, \
        'F-29 I5 violated: target mutated after failed os.replace'
    assert app_config._config == cached_before, \
        'F-29 I2/I5 violated: cache was invalidated despite replace failure'


def test_F29_invariant_I5_tmp_cleanup_failure_does_not_swallow_real_error(
    _isolated_config, monkeypatch,
):
    """If both the write AND the cleanup fail, the ORIGINAL exception
    must surface (not the cleanup one). Operators need to see the
    real failure, not a downstream symptom.
    """
    cfg_path = _isolated_config
    _seed(cfg_path, {'role': 'standalone', 'version': '1.0.0'})

    def _failing_replace(src, dst):
        raise PermissionError('original failure — must propagate')

    real_unlink = type(cfg_path).unlink

    def _failing_unlink(self, *args, **kwargs):
        # Cleanup fails too; original exception must still win.
        raise OSError('cleanup failure — should be swallowed')

    monkeypatch.setattr('utils.app_config.os.replace', _failing_replace)
    monkeypatch.setattr('pathlib.Path.unlink', _failing_unlink)

    # The PermissionError ("original") must propagate, NOT the
    # OSError from the unlink cleanup.
    with pytest.raises(PermissionError, match='original failure'):
        app_config.update_atomic({'rpc_log_level': 'debug'})


def test_F29_invariant_I1_partial_write_never_visible_to_concurrent_readers(
    _isolated_config, monkeypatch,
):
    """Invariant I1: a reader that observes the target file at any
    moment sees EITHER the pre-write contents OR the post-write
    contents — never a partial / interleaved blob.

    Mechanism: ``os.replace`` is atomic at the filesystem layer. We
    cannot directly verify the "no half-written" guarantee from
    Python without filesystem-level fault injection, but we CAN
    pin the contract that:
      (a) `write_text` writes to a sibling .tmp, not target;
      (b) target is only ever touched via `os.replace`.
    A future patch that bypasses (a) or (b) would break I1 — this
    test fails loudly in that case.
    """
    cfg_path = _isolated_config
    _seed(cfg_path, {'role': 'standalone', 'version': '1.0.0'})

    written_paths: list[str] = []

    real_write_text = type(cfg_path).write_text

    def _spy_write_text(self, *args, **kwargs):
        written_paths.append(str(self))
        return real_write_text(self, *args, **kwargs)

    monkeypatch.setattr('pathlib.Path.write_text', _spy_write_text)

    app_config.update_atomic({'rpc_log_level': 'debug'})

    # I1 invariant: every write_text inside update_atomic must target
    # a .tmp sibling, NEVER the canonical path directly.
    target_str = str(cfg_path)
    direct_writes = [p for p in written_paths if p == target_str]
    assert not direct_writes, (
        f'F-29 I1 violated: direct write_text on target path '
        f'(bypasses os.replace atomicity): {direct_writes}'
    )
    # And SOME write_text must have happened (sanity).
    tmp_writes = [p for p in written_paths if p.endswith('.tmp')]
    assert tmp_writes, (
        'expected at least one .tmp write inside update_atomic'
    )


def test_F29_invariant_I3_lock_held_across_read_merge_write(_isolated_config):
    """Invariant I3: the read+merge+write+invalidate sequence runs
    under a single ``_config_lock`` acquisition. We pin this by
    starting a parallel writer that tries to land BETWEEN our read
    and write — it must wait for the first writer to fully finish.
    """
    cfg_path = _isolated_config
    _seed(cfg_path, {'role': 'standalone', 'version': '1.0.0'})

    barrier = threading.Barrier(2)
    second_writer_landed_at: list[float] = []
    first_writer_finished_at: list[float] = []

    real_replace = __import__('os').replace

    def _slow_replace(src, dst):
        # Simulate a slow os.replace so the second writer has a
        # chance to race in if the lock isn't held across the call.
        result = real_replace(src, dst)
        import time as _t
        _t.sleep(0.05)
        first_writer_finished_at.append(_t.monotonic())
        return result

    def first_writer():
        from unittest import mock as _mock
        barrier.wait()
        with _mock.patch('utils.app_config.os.replace', _slow_replace):
            app_config.update_atomic({'first': 'value'})

    def second_writer():
        import time as _t
        barrier.wait()
        # Give the first writer a head-start so it grabs the lock first.
        _t.sleep(0.01)
        app_config.update_atomic({'second': 'value'})
        second_writer_landed_at.append(_t.monotonic())

    t1 = threading.Thread(target=first_writer)
    t2 = threading.Thread(target=second_writer)
    t1.start(); t2.start()
    t1.join(timeout=10); t2.join(timeout=10)
    assert not t1.is_alive() and not t2.is_alive(), 'writer hung'

    # Both writes must be present in the final file (proving merge
    # picked up both) — and the second writer must have STARTED its
    # critical section AFTER the first writer FINISHED.
    final = json.loads(cfg_path.read_text(encoding='utf-8'))
    assert final.get('first') == 'value', 'first writer lost'
    assert final.get('second') == 'value', 'second writer lost'

    assert first_writer_finished_at and second_writer_landed_at, \
        'instrumentation did not record both events'
    assert second_writer_landed_at[0] >= first_writer_finished_at[0], (
        'F-29 I3 violated: second writer landed BEFORE first writer '
        'finished — _config_lock not held across the full sequence'
    )


def test_tls_cert_persistence_failure_is_non_fatal(
    _isolated_config, monkeypatch, tmp_path,
):
    """update_atomic raising must NOT crash ensure_self_signed_cert."""
    cfg_path = _isolated_config
    _seed(cfg_path, {'role': 'standalone', 'version': '1.0.0'})

    from utils import tls_cert
    fake_cert = tmp_path / 'server.crt'
    fake_key = tmp_path / 'server.key'
    fake_cert.write_bytes(b'cert')
    fake_key.write_bytes(b'key')

    monkeypatch.setattr(tls_cert, 'is_available', lambda: True)
    monkeypatch.setattr(tls_cert, '_default_tls_dir', lambda: tmp_path)
    monkeypatch.setattr(tls_cert, '_generate_cert_and_key',
                        lambda out_dir, advertise_host: (fake_cert, fake_key))
    monkeypatch.setattr(tls_cert, 'certificate_fingerprint', lambda p: 'fp')

    def _boom(*args, **kwargs):
        raise OSError('disk full')
    monkeypatch.setattr(app_config, 'update_atomic', _boom)

    # MUST return cert/key tuple — persistence is a non-fatal best-effort step.
    result = tls_cert.ensure_self_signed_cert(advertise_host='localhost')
    assert result == (fake_cert, fake_key)
