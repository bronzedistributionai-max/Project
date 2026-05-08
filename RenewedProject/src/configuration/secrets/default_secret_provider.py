"""``DefaultSecretProvider`` — backend probe + selection + plaintext-prohibited.

Per Configuration Blueprint §6.3 + §7.

Algorithm:
1. At construction: probe backends in priority order (DPAPI → Fernet).
2. Selected backend cached for process lifetime.
3. Persistence layer: secrets stored in a single JSON file under
   ``%LOCALAPPDATA%\\TrademarkMonitor\\.secrets.json``. Each entry =
   ``{key: base64(ciphertext)}`` where ciphertext is the self-describing
   ``b'<backend>:' + blob``.
4. Required secrets fail-closed if backend cannot decrypt OR secret missing.
5. Plaintext PROHIBITED for required secrets per Blueprint §3.6 + §7.6.
   Dev override: ``TRADEM_ALLOW_PLAINTEXT_SECRETS=1`` env var + non-frozen
   build + non-required secret.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import secrets
import sys
import threading
from pathlib import Path

from configuration.errors import (
    PlaintextRequiredSecretError,
    SecretBackendError,
    SecretUnavailableError,
    StorageUnavailableError,
)
from configuration.registry.settings_registry import SettingsDefinitionRegistry
from configuration.secrets.dpapi_backend import DPAPIBackend
from configuration.secrets.entropy import EntropyManager, default_entropy_path
from configuration.secrets.fernet_backend import FernetBackend
from configuration.secrets.secret_provider import SecretBackend
from configuration.secrets.secret_value import SecretValue

_LOGGER = logging.getLogger('configuration.secrets.default_secret_provider')


def default_secrets_path() -> Path:
    """Return the canonical secrets file path."""
    localappdata = os.environ.get('LOCALAPPDATA')
    if localappdata:
        return Path(localappdata) / 'TrademarkMonitor' / '.secrets.json'
    return Path.home() / '.config' / 'TrademarkMonitor' / '.secrets.json'


class DefaultSecretProvider:
    """Default ``SecretProvider`` concrete: backend probe + selection + JSON persistence.

    Source: Configuration Blueprint §6.3 + §7.
    """

    def __init__(
        self,
        *,
        registry: SettingsDefinitionRegistry,
        entropy_manager: EntropyManager,
        backends: tuple[SecretBackend, ...] | None = None,
        secrets_path: Path | None = None,
        allow_plaintext_dev_override: bool = False,
    ) -> None:
        """Construct the provider.

        Args:
            registry: ``SettingsDefinitionRegistry`` used to look up
                ``is_required_for_role`` per key.
            entropy_manager: ``EntropyManager`` shared by backends.
            backends: Override the default ``(DPAPIBackend, FernetBackend)``
                priority order. Tests may inject fakes.
            secrets_path: Override the default secrets file path.
            allow_plaintext_dev_override: Forwarded from ``SecurityConfig``;
                gates the dev-mode plaintext escape (per Blueprint §6.3 +
                Phase 2 D-22). Production MUST pass False.
        """
        self._registry = registry
        self._entropy_manager = entropy_manager
        self._secrets_path = secrets_path or default_secrets_path()
        self._allow_plaintext_dev_override = allow_plaintext_dev_override
        self._lock = threading.RLock()
        self._secrets_path.parent.mkdir(parents=True, exist_ok=True)

        if backends is None:
            backends = (
                DPAPIBackend(entropy_manager),
                FernetBackend(entropy_manager),
            )
        self._available_backends = tuple(b for b in backends if b.is_available())
        if not self._available_backends:
            raise SecretBackendError(
                'no secret backend available — at least one of DPAPI / Fernet '
                'must be importable; check Configuration installation'
            )
        # Pick the highest-priority available backend.
        self._active_backend: SecretBackend = self._available_backends[0]
        _LOGGER.info(
            'DefaultSecretProvider selected backend %r (probed: %r)',
            self._active_backend.name,
            [b.name for b in self._available_backends],
        )

    @property
    def active_backend_name(self) -> str:
        """Return the name of the currently selected backend (diagnostic)."""
        return self._active_backend.name

    @property
    def available_backend_names(self) -> tuple[str, ...]:
        """Return all backends that probed available at construction."""
        return tuple(b.name for b in self._available_backends)

    # ----------------------------------------------------------------- #
    # Public Protocol surface
    # ----------------------------------------------------------------- #

    def get(self, key: str, *, required: bool) -> SecretValue:
        """Retrieve a secret value.

        Required + missing → ``SecretUnavailableError`` (boot fails loud).
        Optional + missing → ``SecretValue('')`` returned + degraded-mode
        log entry.
        """
        with self._lock:
            self._enforce_plaintext_policy(key, required=required)
            store = self._load_store()
            entry = store.get(key)
            if entry is None:
                if required:
                    raise SecretUnavailableError(
                        f'required secret {key!r} is not available — '
                        'boot fails loud per Blueprint §13.8'
                    )
                _LOGGER.info(
                    'optional secret %r not present — returning empty value (degraded mode)',
                    key,
                )
                return SecretValue('')
            ciphertext = base64.b64decode(entry.encode('ascii'))
            plaintext_bytes = self._active_backend.decrypt(ciphertext)
            return SecretValue(plaintext_bytes.decode('utf-8'))

    def set(self, key: str, value: SecretValue, *, required: bool) -> None:
        """Store a secret value via the active backend."""
        with self._lock:
            self._enforce_plaintext_policy(key, required=required)
            plaintext_bytes = value.get_secret_value().encode('utf-8')
            ciphertext = self._active_backend.encrypt(plaintext_bytes)
            store = self._load_store()
            store[key] = base64.b64encode(ciphertext).decode('ascii')
            self._save_store(store)

    def rotate(self, key: str, *, required: bool) -> SecretValue:
        """Generate a new cryptographic value, store it, return it.

        Per Blueprint §7.10: 32+ bytes of cryptographic random material
        encoded as URL-safe base64 (text-safe for transport).
        """
        new_value = secrets.token_urlsafe(32)  # 32 bytes → ~43 chars base64
        wrapped = SecretValue(new_value)
        self.set(key, wrapped, required=required)
        _LOGGER.info('secret %r rotated (new value generated)', key)
        return wrapped

    def delete(self, key: str) -> None:
        """Remove ``key`` from the store. No-op if missing."""
        with self._lock:
            store = self._load_store()
            if key in store:
                del store[key]
                self._save_store(store)

    def exists(self, key: str) -> bool:
        """Return True iff ``key`` is present in the store."""
        with self._lock:
            return key in self._load_store()

    # ----------------------------------------------------------------- #
    # Internal: storage I/O + plaintext policy
    # ----------------------------------------------------------------- #

    def _load_store(self) -> dict[str, str]:
        """Read the JSON store file. Returns ``{}`` if missing."""
        if not self._secrets_path.exists():
            return {}
        try:
            raw = self._secrets_path.read_bytes()
        except OSError as exc:
            raise StorageUnavailableError(
                f'cannot read secrets file at {self._secrets_path}: {exc}'
            ) from exc
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise StorageUnavailableError(
                f'secrets file at {self._secrets_path} is corrupt: {exc}'
            ) from exc
        if not isinstance(data, dict):
            raise StorageUnavailableError(
                f'secrets file at {self._secrets_path} is not a JSON object'
            )
        return {str(k): str(v) for k, v in data.items()}

    def _save_store(self, store: dict[str, str]) -> None:
        """Atomically write the JSON store file."""
        body = json.dumps(store, indent=2, sort_keys=True)
        body_bytes = body.encode('utf-8')
        tmp_path = self._secrets_path.with_suffix(self._secrets_path.suffix + '.tmp')
        try:
            fd = os.open(
                str(tmp_path),
                os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                0o600,
            )
            with os.fdopen(fd, 'wb') as fout:
                fout.write(body_bytes)
                fout.flush()
                os.fsync(fout.fileno())
            os.replace(tmp_path, self._secrets_path)
        except OSError as exc:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise StorageUnavailableError(
                f'cannot save secrets file to {self._secrets_path}: {exc}'
            ) from exc

    def _enforce_plaintext_policy(self, key: str, *, required: bool) -> None:
        """Reject plaintext storage of required secrets per Blueprint §3.6 + §7.6.

        Raises:
            PlaintextRequiredSecretError: required secret + plaintext mode.
        """
        # The backend itself is never "plaintext" in first-impl (DPAPI / Fernet
        # both encrypt). The check applies to the dev-mode override only.
        if not required:
            return
        # Required secret — even if dev override is enabled, refuse
        # plaintext for required keys.
        if not self._allow_plaintext_dev_override:
            return
        # Frozen build always rejects plaintext per Blueprint §7.6.
        if getattr(sys, 'frozen', False):
            raise PlaintextRequiredSecretError(
                'plaintext mode rejected in frozen build (Blueprint §7.6)'
            )
        # Required secret + dev override = still rejected.
        raise PlaintextRequiredSecretError(
            f'required secret {key!r} cannot be stored in plaintext mode (Blueprint §3.6 + §7.6)'
        )


def create_default_secret_provider(
    *,
    registry: SettingsDefinitionRegistry,
    entropy_path: Path | None = None,
    secrets_path: Path | None = None,
    allow_plaintext_dev_override: bool = False,
) -> DefaultSecretProvider:
    """Factory for the default provider with common defaults.

    Used by Lifecycle composition root. Tests should construct the provider
    directly with explicit ``EntropyManager`` + backends for isolation.
    """
    entropy_manager = EntropyManager(entropy_path or default_entropy_path())
    return DefaultSecretProvider(
        registry=registry,
        entropy_manager=entropy_manager,
        secrets_path=secrets_path,
        allow_plaintext_dev_override=allow_plaintext_dev_override,
    )
