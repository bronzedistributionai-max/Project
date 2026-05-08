"""``LocalMachineConfigStore`` — JSON file backend with atomic write + RLock.

Per Configuration Blueprint §6.1.

CRITICAL invariants:
- ``CFG-LS-01`` atomic write: tmp + fsync + os.replace + RLock (renamed
  from legacy F-008 per Batch 13 / F-026).
- F-29 atomic update_atomic: concurrent writes do not corrupt the file.
- Schema version embedded in JSON top-level field ``config_schema_version``.
- Backup before migration; corruption recovery via backup-restore.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import threading
from pathlib import Path

from configuration.errors import (
    ConfigurationCorruptError,
    StorageUnavailableError,
)
from configuration.models.local_machine_config import LocalMachineConfig

_LOGGER = logging.getLogger('configuration.stores.local_machine_config_store')


def default_local_config_path() -> Path:
    """Return the canonical local config path.

    - Windows: ``%LOCALAPPDATA%\\TrademarkMonitor\\local_config.json``.
    - Cross-platform fallback (CI / Linux / Mac): ``~/.config/TrademarkMonitor/local_config.json``.

    Source: Configuration Blueprint §6.1.
    """
    localappdata = os.environ.get('LOCALAPPDATA')
    if localappdata:
        return Path(localappdata) / 'TrademarkMonitor' / 'local_config.json'
    # Cross-platform fallback per Phase 2 D-09.
    return Path.home() / '.config' / 'TrademarkMonitor' / 'local_config.json'


class LocalMachineConfigStore:
    """JSON file backend for ``LocalMachineConfig``.

    Source: Configuration Blueprint §6.1.

    Atomic write strategy (CFG-LS-01):
    1. Serialize new config to JSON bytes.
    2. Write to ``<path>.tmp``.
    3. ``os.fsync(fd)`` to flush to disk.
    4. ``os.replace(<tmp>, <final>)`` — atomic on POSIX + Windows.
    5. Single ``RLock`` per store instance protects read-modify-write.

    Corruption recovery:
    - Detect: JSON parse error OR Pydantic validation failure.
    - Step 1: log loud + attempt backup restore.
    - Step 2: if no backup → raise ``ConfigurationCorruptError`` (caller
      decides recovery: re-setup wizard / use defaults / abort).
    """

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._lock = threading.RLock()
        # Ensure parent directory exists at construction time so writes
        # don't require directory-creation under the lock.
        self._path.parent.mkdir(parents=True, exist_ok=True)

    @property
    def path(self) -> Path:
        """Return the underlying file path (read-only)."""
        return self._path

    @property
    def exists(self) -> bool:
        """Return True iff the underlying file exists."""
        return self._path.exists()

    # ----------------------------------------------------------------- #
    # Read
    # ----------------------------------------------------------------- #

    def load(self) -> LocalMachineConfig:
        """Load + validate the local config from disk.

        Returns the validated typed view.

        Raises:
            FileNotFoundError: if the file doesn't exist (caller should
                trigger first-run flow per Blueprint §14.1).
            ConfigurationCorruptError: JSON parse OR Pydantic validation failure
                AND no backup available.
            StorageUnavailableError: file system permission denied / disk error.
        """
        with self._lock:
            if not self._path.exists():
                raise FileNotFoundError(f'local config file not found at {self._path}')
            try:
                raw = self._path.read_bytes()
            except OSError as exc:
                raise StorageUnavailableError(
                    f'cannot read local config file at {self._path}: {exc}'
                ) from exc
            # First, validate JSON parses cleanly (corruption detection).
            try:
                json.loads(raw.decode('utf-8'))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                _LOGGER.error(
                    'local config corruption detected (JSON parse failed): %s',
                    exc,
                )
                # Attempt backup restore.
                if self._restore_from_backup():
                    raw = self._path.read_bytes()
                else:
                    raise ConfigurationCorruptError(
                        f'local config at {self._path} is corrupt and no backup is available: {exc}'
                    ) from exc
            # Use ``model_validate_json`` for proper JSON-mode coercion
            # (string-valued enum members → enum instances), bypassing the
            # ``strict=True`` Python-mode rejection of string enum values.
            try:
                return LocalMachineConfig.model_validate_json(raw)
            except Exception as exc:
                _LOGGER.error('local config schema validation failed: %s', exc)
                if self._restore_from_backup():
                    raw = self._path.read_bytes()
                    return LocalMachineConfig.model_validate_json(raw)
                raise ConfigurationCorruptError(
                    f'local config at {self._path} failed schema validation '
                    f'and no backup is available: {exc}'
                ) from exc

    # ----------------------------------------------------------------- #
    # Write (atomic — CFG-LS-01 / F-29)
    # ----------------------------------------------------------------- #

    def save(self, config: LocalMachineConfig) -> None:
        """Atomically persist ``config`` to disk.

        Implements CFG-LS-01 (tmp + fsync + os.replace + RLock).

        Raises:
            StorageUnavailableError: file system permission denied / disk error.
        """
        # Serialize OUTSIDE the lock to keep critical section short.
        payload = config.model_dump(mode='json')
        body = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True)
        body_bytes = body.encode('utf-8')
        with self._lock:
            tmp_path: Path | None = None
            try:
                # Write tmp file in same directory (so os.replace is atomic
                # within the same filesystem).
                fd, tmp_str = tempfile.mkstemp(
                    prefix=self._path.name,
                    suffix='.tmp',
                    dir=str(self._path.parent),
                )
                tmp_path = Path(tmp_str)
                try:
                    with os.fdopen(fd, 'wb') as fout:
                        fout.write(body_bytes)
                        fout.flush()
                        os.fsync(fout.fileno())
                except Exception:
                    # File handle already closed if fdopen succeeded.
                    raise
                os.replace(tmp_path, self._path)
                tmp_path = None  # successful replace — don't unlink
                _LOGGER.debug('local config saved to %s', self._path)
            except OSError as exc:
                raise StorageUnavailableError(
                    f'cannot save local config to {self._path}: {exc}'
                ) from exc
            finally:
                # Cleanup leftover tmp file on failure.
                if tmp_path is not None and tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        _LOGGER.warning('failed to clean up tmp file %s', tmp_path)

    # ----------------------------------------------------------------- #
    # Backup (Blueprint §6.1 + §15.3)
    # ----------------------------------------------------------------- #

    def backup_before_migration(self, from_version: int) -> Path:
        """Copy current config to ``<path>.backup-v{from_version}`` before migration.

        Returns the backup path.

        Raises:
            FileNotFoundError: if the source file doesn't exist.
            StorageUnavailableError: file system error.
        """
        with self._lock:
            if not self._path.exists():
                raise FileNotFoundError(f'cannot backup non-existent file {self._path}')
            backup_path = self._path.with_name(f'{self._path.name}.backup-v{from_version}')
            try:
                shutil.copy2(self._path, backup_path)
            except OSError as exc:
                raise StorageUnavailableError(
                    f'cannot create backup at {backup_path}: {exc}'
                ) from exc
            _LOGGER.info(
                'local config backup created at %s (from version %d)',
                backup_path,
                from_version,
            )
            return backup_path

    def _restore_from_backup(self) -> bool:
        """Attempt to restore the latest backup. Returns True on success.

        Lock MUST be held by the caller.
        """
        backups = sorted(
            self._path.parent.glob(f'{self._path.name}.backup-v*'),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not backups:
            _LOGGER.error('local config backup restore: no backup files found')
            return False
        latest = backups[0]
        try:
            shutil.copy2(latest, self._path)
        except OSError as exc:
            _LOGGER.error('local config backup restore from %s failed: %s', latest, exc)
            return False
        _LOGGER.info('local config restored from backup %s', latest)
        return True
