"""Tests for ``configuration.secrets`` package — entropy + Fernet + provider."""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from configuration.errors import (
    PlaintextRequiredSecretError,
    SecretCorruptedError,
    SecretUnavailableError,
)
from configuration.registry import build_default_registry
from configuration.secrets import (
    DefaultSecretProvider,
    EntropyManager,
    FernetBackend,
    SecretProvider,
    SecretValue,
)
from configuration.secrets.cache_integrity import (
    cache_integrity_digest,
    verify_cache_integrity,
)
from configuration.secrets.entropy import ENTROPY_SIZE_BYTES

# -------------------------------------------------------------------- #
# Cache integrity (F-027)
# -------------------------------------------------------------------- #


def test_cache_integrity_digest_matches():
    data = b'\x01\x02\x03'
    digest = cache_integrity_digest(data)
    verify_cache_integrity(data, digest)  # no raise


def test_cache_integrity_mismatch_raises():
    data = b'\x01\x02\x03'
    bad_digest = cache_integrity_digest(b'\x99')
    with pytest.raises(SecretCorruptedError):
        verify_cache_integrity(data, bad_digest)


# -------------------------------------------------------------------- #
# EntropyManager (F-004 lock + F-27 32-byte + F-027)
# -------------------------------------------------------------------- #


def test_entropy_manager_creates_32_byte_file_on_first_access(tmp_path):
    em = EntropyManager(tmp_path / 'entropy.bin')
    entropy = em.get_entropy()
    assert len(entropy) == ENTROPY_SIZE_BYTES == 32
    assert (tmp_path / 'entropy.bin').exists()


def test_entropy_manager_reuses_cached_entropy(tmp_path):
    em = EntropyManager(tmp_path / 'entropy.bin')
    a = em.get_entropy()
    b = em.get_entropy()
    assert a == b


def test_entropy_manager_persists_across_instances(tmp_path):
    em1 = EntropyManager(tmp_path / 'entropy.bin')
    a = em1.get_entropy()
    em2 = EntropyManager(tmp_path / 'entropy.bin')
    b = em2.get_entropy()
    assert a == b


def test_entropy_manager_wrong_size_file_raises(tmp_path):
    """Defensive: existing file with wrong size = corruption (manual recovery)."""
    path = tmp_path / 'entropy.bin'
    path.write_bytes(b'\x01\x02\x03')  # 3 bytes, not 32
    em = EntropyManager(path)
    from configuration.errors import StorageUnavailableError

    with pytest.raises(StorageUnavailableError):
        em.get_entropy()


# -------------------------------------------------------------------- #
# Fernet round-trip
# -------------------------------------------------------------------- #


def test_fernet_round_trip(tmp_path):
    em = EntropyManager(tmp_path / 'entropy.bin')
    backend = FernetBackend(em)
    plaintext = b'hello world'
    ciphertext = backend.encrypt(plaintext)
    assert ciphertext.startswith(b'fernet:')
    decrypted = backend.decrypt(ciphertext)
    assert decrypted == plaintext


def test_fernet_decrypt_wrong_prefix_raises(tmp_path):
    from configuration.errors import SecretBackendError

    em = EntropyManager(tmp_path / 'entropy.bin')
    backend = FernetBackend(em)
    with pytest.raises(SecretBackendError):
        backend.decrypt(b'not_fernet:something')


def test_fernet_decrypt_tampered_raises(tmp_path):
    em = EntropyManager(tmp_path / 'entropy.bin')
    backend = FernetBackend(em)
    ciphertext = backend.encrypt(b'hello')
    # Tamper a byte in the body.
    tampered = bytearray(ciphertext)
    tampered[-1] ^= 0xFF
    with pytest.raises(SecretCorruptedError):
        backend.decrypt(bytes(tampered))


@settings(max_examples=10, suppress_health_check=[HealthCheck.too_slow])
@given(st.binary(min_size=1, max_size=256))
def test_hypothesis_fernet_round_trip(plaintext: bytes) -> None:
    """Hypothesis: any binary plaintext encrypts + decrypts to itself."""
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as td:
        em = EntropyManager(Path(td) / 'entropy.bin')
        backend = FernetBackend(em)
        ciphertext = backend.encrypt(plaintext)
        decrypted = backend.decrypt(ciphertext)
        assert decrypted == plaintext


# -------------------------------------------------------------------- #
# DefaultSecretProvider (Fernet-only setup for cross-platform CI)
# -------------------------------------------------------------------- #


def _make_provider(tmp_path, *, allow_plaintext_dev_override=False):
    em = EntropyManager(tmp_path / 'entropy.bin')
    return DefaultSecretProvider(
        registry=build_default_registry(),
        entropy_manager=em,
        backends=(FernetBackend(em),),
        secrets_path=tmp_path / 'secrets.json',
        allow_plaintext_dev_override=allow_plaintext_dev_override,
    )


def test_provider_satisfies_protocol(tmp_path):
    sp = _make_provider(tmp_path)
    assert isinstance(sp, SecretProvider)


def test_provider_set_then_get_round_trip(tmp_path):
    sp = _make_provider(tmp_path)
    sp.set('auth.bearer_token', SecretValue('xxxxxxxx' * 4), required=True)
    val = sp.get('auth.bearer_token', required=True)
    assert val.get_secret_value() == 'xxxxxxxx' * 4


def test_provider_required_missing_raises(tmp_path):
    sp = _make_provider(tmp_path)
    with pytest.raises(SecretUnavailableError):
        sp.get('database.password', required=True)


def test_provider_optional_missing_returns_empty(tmp_path):
    sp = _make_provider(tmp_path)
    val = sp.get('logging.sentry_user_salt', required=False)
    assert val.get_secret_value() == ''


def test_provider_rotate_returns_new_value(tmp_path):
    sp = _make_provider(tmp_path)
    sp.set('auth.bearer_token', SecretValue('old_value_32+chars_xxxxxxxxxxxxxxx'), required=True)
    new = sp.rotate('auth.bearer_token', required=True)
    assert new.get_secret_value() != 'old_value_32+chars_xxxxxxxxxxxxxxx'
    # New value persisted.
    fetched = sp.get('auth.bearer_token', required=True)
    assert fetched.get_secret_value() == new.get_secret_value()


def test_provider_delete_removes(tmp_path):
    sp = _make_provider(tmp_path)
    sp.set('logging.sentry_user_salt', SecretValue('salt_value'), required=False)
    assert sp.exists('logging.sentry_user_salt')
    sp.delete('logging.sentry_user_salt')
    assert not sp.exists('logging.sentry_user_salt')


def test_provider_active_backend_is_fernet(tmp_path):
    sp = _make_provider(tmp_path)
    assert sp.active_backend_name == 'fernet'


def test_provider_persistence_across_instances(tmp_path):
    sp1 = _make_provider(tmp_path)
    sp1.set('auth.bearer_token', SecretValue('persist_test_32+chars_xxxxxxxxxxx'), required=True)

    sp2 = _make_provider(tmp_path)
    val = sp2.get('auth.bearer_token', required=True)
    assert val.get_secret_value() == 'persist_test_32+chars_xxxxxxxxxxx'


# -------------------------------------------------------------------- #
# Plaintext PROHIBITED for required (Phase 2 D-22)
# -------------------------------------------------------------------- #


def test_plaintext_required_secret_rejected_with_dev_override(tmp_path):
    """Per Blueprint §3.6 + §7.6: required secret + plaintext mode = REJECT.

    Even with dev override enabled, required secrets are not allowed in
    plaintext mode.
    """
    sp = _make_provider(tmp_path, allow_plaintext_dev_override=True)
    with pytest.raises(PlaintextRequiredSecretError):
        sp.set('database.password', SecretValue('plaintext_attempt'), required=True)


def test_optional_secret_with_dev_override_allowed(tmp_path):
    """Optional secrets bypass the plaintext check entirely."""
    sp = _make_provider(tmp_path, allow_plaintext_dev_override=True)
    # Optional → no plaintext-policy check.
    sp.set('logging.sentry_user_salt', SecretValue('salt'), required=False)
    assert sp.exists('logging.sentry_user_salt')
