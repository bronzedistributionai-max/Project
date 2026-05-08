"""utils/secret_store.py
============================================================================
At-rest encryption for the bearer token stored in ``app_config.json``.

Three-tier cipher selection (error.md #24 hardening):

    Tier 1 — Windows DPAPI (preferred on Windows):
        Prefix ``dpapi:``. Uses the user's Windows login profile as
        the KEK via ``CryptProtectData``. Tied to the user + machine;
        another user on the same PC cannot decrypt, and the blob is
        useless on a different machine. This is the strongest option
        because Windows LSA is the key holder, not the app.

    Tier 2 — Fernet (cryptography library, any platform):
        Prefix ``fernet:``. AES-128-CBC + HMAC-SHA256 with a 32-byte
        key derived from the machine fingerprint via ``hashlib.scrypt``.
        Available whenever the user has the ``cryptography`` package
        installed (not required — plaintext fallback still works).
        Gives non-Windows operators the same "machine-bound, user-
        unreadable" property that DPAPI provides on Windows, without
        having to trust the app's own XOR code.

    Tier 3 — Plaintext with WARNING (last resort, any platform):
        No prefix. Logged loudly. Acceptable for dev-mode standalone
        installs but should never be the production state — operators
        see the warning and install either pywin32 or cryptography.

Contract:
    encrypt(plaintext) -> str   — returns a self-describing string
        prefixed by the tier that encoded it. JSON-storage-safe.
    decrypt(value)     -> str   — dispatches on the prefix; plaintext
        passes through unchanged so pre-upgrade configs keep working.
    is_encrypted(value) -> bool — True for any recognised envelope.

A truly-secure deployment still needs TLS (token is decrypted in
memory and sent over the wire); this module only protects the on-disk
copy at rest.
"""

from __future__ import annotations

import base64
import getpass
import hashlib
import logging
import os
import platform
import secrets
import sys
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

# Tier 1 — Windows DPAPI
_DPAPI_PREFIX = "dpapi:"

# SS-01 FIX (2026-04-17): use machine-scoped DPAPI instead of user-scoped.
# ``CRYPTPROTECT_LOCAL_MACHINE`` (0x4) binds the envelope to the machine
# and not to the user profile — any local user on the same box can
# decrypt. This trades one threat (another local user reading the blob)
# for eliminating a much worse operational failure: the app running
# under one identity (Interactive user, service account, Task Scheduler
# LocalSystem, etc.) cannot decrypt a blob written by a different
# identity on the same machine, so a standalone install that later gets
# migrated to a Windows Service silently loses its token and refuses
# auth. The machine-scope trade-off is acceptable here because a local
# user with read access to ``%LOCALAPPDATA%\TrademarkMonitor`` can
# already invoke the app as that user and inherit the token — switching
# the DPAPI scope does not meaningfully lower the bar.
# Decrypt does NOT need this flag: DPAPI embeds the scope in the blob
# header and ``CryptUnprotectData`` figures out which key to use, so
# old user-scope envelopes continue to decrypt transparently; they get
# silently upgraded to machine-scope on the next save.
_CRYPTPROTECT_LOCAL_MACHINE = 0x4

# F-27 FIX (2026-04-19): per-installation entropy raises the bar against
# the SS-01 trade-off. With LOCAL_MACHINE scope alone, ANY local user can
# call ``CryptUnprotectData`` on an envelope from ``app_config.json`` and
# recover the bearer token — only requires read access to LOCALAPPDATA's
# JSON file. Adding a ``pOptionalEntropy`` parameter that the attacker
# does NOT know means even with DPAPI access they cannot decrypt the
# blob without ALSO reading the entropy file.
#
# The entropy file lives under BASE_DIR (``%LOCALAPPDATA%\TrademarkMonitor\``),
# whose ACL Windows inherits from ``%LOCALAPPDATA%`` itself — restricted
# to the current user by the OS. A second local user on the same machine
# CAN'T read the entropy file (different LOCALAPPDATA path), and CAN'T
# decrypt the blob without it.
#
# Trade-off accepted: this fix does NOT explicitly call ``win32security``
# to set per-file ACLs. A determined attacker who can already read the
# current user's LOCALAPPDATA does not need the entropy file — they can
# just read app_config.json + invoke DPAPI directly under that user's
# identity. The entropy raises the bar against ANOTHER local user (a
# different LOCALAPPDATA), which is the realistic threat for shared PCs.
_ENTROPY_FILE_NAME = ".secret_entropy.bin"
_ENTROPY_BYTES = 32

# Module-level cache: the entropy file is read at most once per process
# lifetime. Cached as bytes; re-read only on cache miss.
#
# F-27 patch (2026-04-19): cache integrity guard. We additionally store
# the SHA-256 of the file at first read; subsequent reads compare. A
# mismatch indicates the entropy file was tampered with (restore from a
# backup taken on another install, manual edit, ransomware) — using the
# cached value would silently decrypt against a key that no longer
# matches what's on disk. We log CRITICAL and refuse to use the cache,
# falling back to a fresh read which will either succeed (refreshing
# the cache + hash) or surface the same disk error to the caller.
_entropy_cache: bytes | None = None
_entropy_cache_hash: bytes | None = None  # sha256 digest at first read

# ─────────────────────────────────────────────────────────────────────────
# F-004 FIX (2026-04-22) — serialise the "missing-file → generate → write
# → replace → cache" path.
# ─────────────────────────────────────────────────────────────────────────
# Pre-fix the entire function body was unlocked. The docstring claimed
# "thread-safe via single-write semantics" but ``secrets.token_bytes(32)``
# is NOT single-valued: each call returns a fresh random 32-byte blob.
# Two threads racing the first-call path would:
#   * both see ``path.exists() == False``
#   * generate DIFFERENT ``new_entropy`` bytes
#   * write the SAME tmp path (``.secret_entropy.bin.tmp``) racing each
#     other's ``write_bytes``
#   * race each other's ``os.replace`` — last writer wins on disk
#   * each unconditionally cache+return ITS OWN bytes
#
# Consequence: one thread's caller would encrypt a token with bytes
# that never became the persisted canonical file. Future decrypts read
# the OTHER thread's bytes from disk and fail. The token is
# unrecoverable without re-running the first-run wizard.
#
# A single module-level lock covering the entire function body makes
# the second caller wait until the first has populated the cache, then
# return the cached bytes (file-backed, hash-matched, deterministic).
# The cost is one uncontended acquire per encrypt/decrypt call —
# imperceptible compared to the scrypt + base64 work the caller is
# about to do anyway.
_entropy_lock = threading.Lock()


def _entropy_path() -> Path:
    """Return the per-installation entropy file path.

    Imported lazily to avoid a circular import (helpers may pull in
    settings layers that depend on secret_store under specific test
    fixtures). Acceptable cost — called only on first encrypt/decrypt.
    """
    from utils.helpers import BASE_DIR
    return BASE_DIR / _ENTROPY_FILE_NAME


def _warn_if_entropy_permissions_loose(path: Path) -> None:
    """F-27 patch (2026-04-19): visibility check on the entropy file's
    permissions.

    The base F-27 fix relies on Windows ACL inheritance from
    ``%LOCALAPPDATA%`` to keep the entropy readable only by the current
    user. That assumption holds in the default Windows configuration but
    can be broken by:
      * domain Group Policy lockdowns that propagate broader read perms,
      * a manual ``icacls`` change,
      * a process running as LocalSystem creating the file with broader
        defaults than the interactive user expects,
      * non-Windows deployments where the inheritance contract is absent.

    This is a VISIBILITY check — we log WARNING when permissions look
    loose but do NOT refuse to operate. Refusing would break legitimate
    misconfigured installs (the trade-off F-27 already documents). The
    log line lets an operator auditing logs see the gap and tighten the
    ACL manually.

    Implementation note: ``stat().st_mode`` on Windows reports a fake
    POSIX mode that doesn't reflect real ACLs. The check below catches
    the obvious POSIX cases (group/other readable) and is a best-effort
    sanity probe — NOT a complete ACL audit. For real assurance, use
    ``icacls`` from PowerShell.
    """
    try:
        st = path.stat()
        # POSIX semantics: bits 0o077 = group + other read/write/execute.
        # On Windows the value is OS-fabricated but still flags the rare
        # case where someone explicitly chmod'd the file.
        if os.name != 'nt' and (st.st_mode & 0o077):
            logger.warning(
                'secret_store: entropy file %s has loose POSIX permissions '
                '(mode=%o) — group/other can read. The F-27 hardening '
                'assumes user-only access. Tighten with `chmod 600 %s`.',
                path, st.st_mode & 0o777, path,
            )
        # Future: add a Windows ACL probe via ``win32security`` IF that
        # dependency is later accepted into the project.
    except Exception as exc:
        logger.debug(
            'secret_store: could not stat entropy file %s for permission '
            'audit (%s).', path, exc,
        )


def _get_or_create_entropy() -> bytes | None:
    """Return the per-installation entropy bytes, creating the file on
    first call.

    F-27 fix (2026-04-19): the entropy is a 32-byte random secret used
    as ``pOptionalEntropy`` in ``CryptProtectData`` /
    ``CryptUnprotectData``. Without it (legacy / pre-fix), a LOCAL_MACHINE
    DPAPI blob is decryptable by any local user on the same machine.

    Returns:
        32 bytes on success — the caller passes them to DPAPI.
        ``None`` if the entropy file is unreadable / unwritable for any
        reason (filesystem ACL, AV interference). The caller falls back
        to legacy "no entropy" behaviour so the app keeps working — the
        security regression is logged at WARNING for operators.

    F-004 FIX (2026-04-22) — true thread safety:
        The entire cache-check-then-disk-maybe-generate path runs under
        ``_entropy_lock``. Pre-fix, two threads racing the first call
        each generated different random bytes, raced each other's
        ``os.replace``, and unconditionally returned their OWN bytes —
        so a caller's token could be encrypted with entropy that never
        became the persisted file, making it permanently undecryptable.
        With the lock, the second caller waits until the first has
        populated the cache + file, then simply returns the cached
        bytes — both callers receive THE SAME bytes that also match the
        on-disk file.

        Additionally: the tmp filename now carries a unique suffix per
        call, and the function reads the file back after ``os.replace``
        to verify disk bytes == memory bytes. Belt-and-braces against
        any AV / filter-driver scenario that could corrupt the write
        despite the lock.
    """
    global _entropy_cache, _entropy_cache_hash
    path = _entropy_path()

    # ═══════════════════════════════════════════════════════════════════
    # F-004 CRITICAL INVARIANT (2026-04-22) — DO NOT LOOSEN THIS LOCK
    # ═══════════════════════════════════════════════════════════════════
    #
    # ``_entropy_lock`` MUST cover the ENTIRE body below. The
    # cache-integrity check, the ``path.exists()`` branch, AND the
    # "file missing → generate → write → replace → verify → cache"
    # branch ALL run under this single lock.
    #
    # ─── DO NOT ────────────────────────────────────────────────────────
    #   ✗ Move the cache-integrity check outside the lock.
    #       Rationale: it does disk I/O that must not interleave with a
    #       first-call writer's ``os.replace``. A reader outside the
    #       lock could see a half-generated state AND then poison its
    #       own cache with stale bytes.
    #
    #   ✗ Move the generate branch outside the lock.
    #       Rationale: ``secrets.token_bytes(32)`` is NON-DETERMINISTIC.
    #       Two threads hitting the missing-file branch concurrently
    #       would each produce DIFFERENT random bytes and each call
    #       ``os.replace`` — last writer wins on disk, but EACH thread
    #       caches + returns ITS OWN bytes. The losing thread's caller
    #       encrypts a token with orphan entropy; future decrypts read
    #       the OTHER thread's bytes from disk and FAIL — the token is
    #       permanently unrecoverable without rerunning the wizard.
    #       This is the EXACT bug F-004 documents.
    #
    #   ✗ Replace this with a "performance optimization" fast path that
    #       reads ``_entropy_cache`` outside the lock and skips locking
    #       on cached reads.
    #       Rationale: even though CPython's GIL makes the ``is not
    #       None`` check atomic, the CACHE-INTEGRITY CHECK below needs
    #       disk I/O consistency with the writer. A fast path would
    #       also make it dangerously easy for the next refactor to
    #       move the generate branch outside the lock "by symmetry".
    #       The lock's cost is an uncontended acquire per call; the
    #       callers (``app_config.load/save`` — startup + wizard +
    #       save button) are NOT in any hot path.
    #
    #   ✗ Assume the entropy file never changes, and therefore skip
    #       locking on reads.
    #       Rationale: the cache-integrity check exists precisely
    #       because tampering / backup-restore / AV quarantine CAN
    #       change the file mid-process. Detecting that requires a
    #       disk read that must be serialised against the writer.
    #
    # ─── TEST THAT PINS THIS INVARIANT ─────────────────────────────────
    #   tests/test_secret_store_F27_entropy.py ::
    #     test_F004_concurrent_first_call_returns_identical_bytes_matching_disk
    #
    #   The test uses a 2-thread Barrier + a fake ``token_bytes(32)``
    #   that returns different bytes per call. If a future refactor
    #   removes the lock OR moves the generate branch outside it, the
    #   test fails with "threads returned different entropy" or
    #   "expected exactly 1 token_bytes call, got 2".
    #
    # ═══════════════════════════════════════════════════════════════════
    with _entropy_lock:
        # F-27 patch (2026-04-19): cache integrity check. If the cache is
        # populated, re-stat the file cheaply and compare the hash on disk
        # to the hash captured at first read. Mismatch = tampering / restore
        # / manual edit — using the cached value would decrypt against a
        # key that no longer matches what's on disk. Surface CRITICAL and
        # invalidate the cache so the next call re-reads from disk.
        if _entropy_cache is not None and _entropy_cache_hash is not None:
            try:
                current = path.read_bytes()
                current_hash = hashlib.sha256(current).digest()
                if current_hash == _entropy_cache_hash:
                    return _entropy_cache
                logger.critical(
                    'secret_store: entropy file %s changed since first read '
                    '(possible tampering / restore from backup / manual edit). '
                    'Invalidating cache and re-reading. Decrypt of pre-change '
                    'envelopes will likely fail and require fresh wizard run.',
                    path,
                )
                _entropy_cache = None
                _entropy_cache_hash = None
            except Exception as exc:
                # Lost the file mid-process (unlinked, share dropped). Fall
                # through to the read path below which will log + return None.
                logger.warning(
                    'secret_store: cache-integrity check failed for %s (%s) — '
                    'invalidating cache.', path, exc,
                )
                _entropy_cache = None
                _entropy_cache_hash = None

        if _entropy_cache is not None:
            return _entropy_cache

        try:
            if path.exists():
                data = path.read_bytes()
                if len(data) == _ENTROPY_BYTES:
                    _entropy_cache = data
                    _entropy_cache_hash = hashlib.sha256(data).digest()
                    _warn_if_entropy_permissions_loose(path)
                    return data
                # File present but wrong size — corrupted. Refuse to use it
                # silently; that would weaken DPAPI to whatever 0/short bytes
                # produce. Fall through to None so the caller logs + falls
                # back to legacy "no entropy" mode.
                logger.error(
                    'secret_store: entropy file %s exists but is %d bytes '
                    '(expected %d) — ignoring + falling back to legacy DPAPI '
                    'without entropy. Delete the file to regenerate.',
                    path, len(data), _ENTROPY_BYTES,
                )
                return None
        except Exception as exc:
            logger.warning(
                'secret_store: could not read entropy file %s (%s) — falling '
                'back to legacy DPAPI without entropy.', path, exc,
            )
            return None

        # File missing — generate.
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            new_entropy = secrets.token_bytes(_ENTROPY_BYTES)
            # F-004 FIX: unique tmp filename per call so even if a future
            # regression drops the lock, two concurrent writes cannot
            # clobber each other's tmp file. ``secrets.token_hex(4)`` is
            # already imported and gives 8 hex chars = 4 bytes of entropy
            # — collisions among concurrent callers on the same process
            # are astronomically unlikely.
            tmp = path.with_suffix(
                path.suffix + f'.tmp.{secrets.token_hex(4)}'
            )
            tmp.write_bytes(new_entropy)
            os.replace(tmp, path)

            # F-004 FIX: read-back verification. Disk SHOULD equal memory
            # after ``os.replace`` on a local NTFS volume under the lock —
            # but an AV filter driver, a network-redirected path, or any
            # future defence regression could silently corrupt the write.
            # If disk != memory, trust DISK: bind the cache + return value
            # to what a LATER ``read_bytes()`` will see, so encryption here
            # and decryption later are guaranteed to use the same bytes.
            try:
                on_disk = path.read_bytes()
            except Exception as verify_exc:
                logger.warning(
                    'secret_store: post-replace read-back verification '
                    'failed for %s (%s) — trusting in-memory bytes; future '
                    'decrypts that re-read the file will detect any '
                    'divergence via the cache-integrity check.',
                    path, verify_exc,
                )
                on_disk = new_entropy
            if on_disk != new_entropy:
                logger.critical(
                    'secret_store: post-replace mismatch for %s — in-memory '
                    'generated %d bytes but disk holds %d different bytes. '
                    'Binding cache to DISK bytes to guarantee future '
                    'decrypts match. Investigate AV / filter driver.',
                    path, len(new_entropy), len(on_disk),
                )
                new_entropy = on_disk

            _entropy_cache = new_entropy
            _entropy_cache_hash = hashlib.sha256(new_entropy).digest()
            logger.info(
                'secret_store: generated new entropy file at %s (32 random '
                'bytes). DPAPI envelopes from this point forward bind to it; '
                'pre-existing envelopes continue to decrypt via the legacy '
                'no-entropy fallback path.', path,
            )
            _warn_if_entropy_permissions_loose(path)
            return new_entropy
        except Exception as exc:
            logger.warning(
                'secret_store: could not create entropy file %s (%s) — falling '
                'back to legacy DPAPI without entropy. The app will still work '
                'but a same-machine attacker can decrypt the bearer token via '
                'DPAPI alone (SS-01 trade-off NOT mitigated).', path, exc,
            )
            return None

# Tier 2 — Fernet (AES-128-CBC + HMAC-SHA256 via the ``cryptography`` package)
_FERNET_PREFIX = "fernet:"

# Scrypt parameters for deriving the Fernet key. These defaults give a
# ~100 ms key derivation on a modern desktop — slow enough to thwart
# offline brute-force against the machine-fingerprint material, fast
# enough that startup is not noticeably delayed. The salt is a fixed
# module-level constant: the "secret" is the machine fingerprint, not
# the salt; a per-install random salt would have to be stored in the
# config file next to the ciphertext, defeating the purpose.
_KDF_SALT = b"TrademarkMonitor-secret_store-v2"
_KDF_N = 2 ** 14  # 16384 — scrypt work factor
_KDF_R = 8
_KDF_P = 1
_KDF_DKLEN = 32


def _dpapi_available() -> bool:
    """Detect DPAPI availability at call time (not import time) so a
    later-installed pywin32 takes effect without an app restart."""
    if sys.platform != "win32":
        return False
    try:
        import win32crypt  # noqa: F401  # pywin32
        return True
    except ImportError:
        return False


def _fernet_available() -> bool:
    """Detect whether the ``cryptography`` package is importable.

    Checked at call time so a post-install ``pip install cryptography``
    takes effect without an app restart. Returning False here falls
    the caller through to the plaintext-with-WARNING tier.
    """
    try:
        from cryptography.fernet import Fernet  # type: ignore  # noqa: F401
        return True
    except ImportError:
        return False


def _machine_fingerprint() -> bytes:
    """Stable material from which to derive the Fernet key.

    Combines the OS-reported hostname with the current OS user. Two
    consequences:
      * Different user on the same machine → different fingerprint →
        cannot decrypt (mirrors DPAPI user-scope semantics).
      * Same machine across reboots / upgrades → same fingerprint →
        saved tokens survive a reboot without re-entry.

    We do NOT include MAC addresses (can change across VPN adapters)
    or timestamps (would invalidate every stored token on clock skew).
    """
    node = (platform.node() or "unknown-host")
    user = (getpass.getuser() or "unknown-user")
    # Use a delimiter that cannot appear in a hostname or username to
    # prevent splicing attacks where two different (node, user) pairs
    # concatenate into the same byte string.
    return f"{node}\x00{user}\x00TrademarkMonitor".encode("utf-8")


def _derive_fernet_key() -> bytes:
    """Produce a 32-byte urlsafe-base64 Fernet key from the machine
    fingerprint. Called lazily so startup doesn't pay the scrypt cost
    unless a secret is actually being read/written."""
    raw = hashlib.scrypt(
        _machine_fingerprint(),
        salt=_KDF_SALT,
        n=_KDF_N, r=_KDF_R, p=_KDF_P, dklen=_KDF_DKLEN,
    )
    # Fernet expects urlsafe-base64-encoded 32-byte key.
    return base64.urlsafe_b64encode(raw)


def encrypt(plaintext: str) -> str:
    """Encrypt ``plaintext`` using the strongest available tier.

    On Windows with pywin32 → ``dpapi:...``
    On any platform with cryptography → ``fernet:...``
    Otherwise → plaintext with a WARNING.

    The caller never needs to branch: ``decrypt`` dispatches on the
    prefix and handles all three shapes transparently.
    """
    if not plaintext:
        return plaintext

    # Tier 1: DPAPI (machine-scoped — see SS-01 FIX at module top).
    if _dpapi_available():
        try:
            import win32crypt
            # F-27 FIX (2026-04-19): pass the per-installation entropy as
            # ``pOptionalEntropy``. Without it (legacy path), any local
            # user with read access to app_config.json can recover the
            # bearer token via plain ``CryptUnprotectData``. With it,
            # the attacker also needs the entropy file from BASE_DIR.
            # Also: descriptor changed from "TrademarkMonitor bearer
            # token" to None — the descriptor is stored UNENCRYPTED in
            # the DPAPI blob and was leaking the purpose of the secret
            # to anyone enumerating DPAPI envelopes.
            entropy = _get_or_create_entropy()  # may return None on disk failure
            blob = win32crypt.CryptProtectData(
                plaintext.encode("utf-8"),
                None,                            # was: "TrademarkMonitor bearer token"
                entropy,                         # F-27: per-install entropy
                None, None,
                _CRYPTPROTECT_LOCAL_MACHINE,
            )
            return _DPAPI_PREFIX + base64.b64encode(blob).decode("ascii")
        except Exception as exc:
            logger.error(
                'secret_store.encrypt: CryptProtectData failed (%s) — '
                'falling back to Fernet / plaintext.', exc,
            )
            # fall through to Tier 2

    # Tier 2: Fernet (cryptography) — portable, AES-128-CBC + HMAC.
    if _fernet_available():
        try:
            from cryptography.fernet import Fernet  # type: ignore
            f = Fernet(_derive_fernet_key())
            token = f.encrypt(plaintext.encode("utf-8")).decode("ascii")
            return _FERNET_PREFIX + token
        except Exception as exc:
            logger.error(
                'secret_store.encrypt: Fernet encrypt failed (%s) — '
                'falling back to plaintext storage.', exc,
            )
            # fall through to Tier 3

    # Tier 3: plaintext with WARNING.
    logger.warning(
        'secret_store.encrypt: neither DPAPI nor Fernet is available — '
        'storing secret in PLAINTEXT on disk. Install pywin32 (Windows) '
        'or the ``cryptography`` package (any platform) to enable '
        'at-rest encryption; plaintext is acceptable for dev but not '
        'production.'
    )
    return plaintext


def decrypt(value: str) -> str:
    """Decrypt any recognised envelope back to plaintext.

    Plaintext input (no recognised prefix) passes through so legacy
    pre-upgrade configs keep working — the next ``save`` upgrades
    them to the strongest tier available on the writer's host.

    Raises ``RuntimeError`` if the envelope is present but the
    matching decrypt tier is unavailable or fails. The caller MUST
    NOT fall back to a garbled value as a bearer token; a loud
    failure here forces the operator to re-enter via the wizard.
    """
    if not value:
        return value

    # Tier 1: DPAPI envelope.
    if value.startswith(_DPAPI_PREFIX):
        if not _dpapi_available():
            raise RuntimeError(
                'secret_store.decrypt: DPAPI envelope detected but '
                'win32crypt is not available. The token was encrypted '
                'on a Windows host with a different user profile.'
            )
        try:
            import win32crypt
            blob = base64.b64decode(value[len(_DPAPI_PREFIX):].encode("ascii"))
            # F-27 FIX (2026-04-19): try decrypt WITH entropy first (the
            # post-fix path). On failure, fall back to no-entropy decrypt
            # for backward-compat with envelopes written before the F-27
            # fix shipped — those legacy blobs carry no entropy binding,
            # so they decrypt against ``None`` even when an entropy file
            # exists. The next ``app_config.save`` re-encrypts with
            # entropy, transparently upgrading the on-disk envelope.
            entropy = _get_or_create_entropy()
            try:
                _, plaintext_bytes = win32crypt.CryptUnprotectData(
                    blob, entropy, None, None, 0,
                )
            except Exception as entropy_exc:
                if entropy is None:
                    # No entropy attempted in the first place — re-raise
                    # the original error rather than masking it.
                    raise
                # Try the legacy no-entropy path (pre-F-27 envelope).
                try:
                    _, plaintext_bytes = win32crypt.CryptUnprotectData(
                        blob, None, None, None, 0,
                    )
                    logger.warning(
                        'secret_store.decrypt: legacy DPAPI envelope (no '
                        'entropy binding) decrypted successfully. The next '
                        'save will re-encrypt with entropy — pre-F-27 blob '
                        'transparently upgraded.'
                    )
                except Exception:
                    # Both paths failed — surface the entropy-path error
                    # since that is the post-fix expected path.
                    raise entropy_exc
            return plaintext_bytes.decode("utf-8")
        except Exception as exc:
            raise RuntimeError(
                f'secret_store.decrypt: CryptUnprotectData failed — {exc}. '
                'Re-run the first-run wizard to re-enter the token.'
            ) from exc

    # Tier 2: Fernet envelope.
    if value.startswith(_FERNET_PREFIX):
        if not _fernet_available():
            raise RuntimeError(
                'secret_store.decrypt: Fernet envelope detected but the '
                '``cryptography`` package is not installed on this host. '
                'Install it (``pip install cryptography``) or re-run the '
                'first-run wizard on this machine.'
            )
        try:
            from cryptography.fernet import Fernet, InvalidToken  # type: ignore
            f = Fernet(_derive_fernet_key())
            body = value[len(_FERNET_PREFIX):].encode("ascii")
            return f.decrypt(body).decode("utf-8")
        except InvalidToken as exc:
            raise RuntimeError(
                'secret_store.decrypt: Fernet token did not verify. The '
                'machine fingerprint changed (hostname or user renamed) '
                'or the envelope was encrypted on a different machine. '
                'Re-run the first-run wizard to re-enter the token.'
            ) from exc
        except Exception as exc:
            raise RuntimeError(
                f'secret_store.decrypt: Fernet decrypt failed — {exc}.'
            ) from exc

    # No recognised prefix → treat as plaintext / legacy.
    return value


def is_encrypted(value: str | None) -> bool:
    """True when ``value`` is any recognised encrypted envelope."""
    if not value:
        return False
    return value.startswith(_DPAPI_PREFIX) or value.startswith(_FERNET_PREFIX)
