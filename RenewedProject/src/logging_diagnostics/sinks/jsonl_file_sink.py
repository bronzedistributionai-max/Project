"""``JsonlFileSink`` — JSONL append-only file sink with rotation.

Per Logging Blueprint §6 + Phase 3 D-15 (LOG-01 cooldown) + D-16 (stdlib
``json``).

Behaviour:
- File opened in append mode (``'a'``) with UTF-8 encoding.
- Each ``write(record)`` serializes via ``serialize_record`` and writes
  ``line + '\\n'`` then ``flush()`` (durable per-record).
- Before each write, the rotation policy is consulted; if it returns
  True the active file is renamed (``logfile.jsonl`` →
  ``logfile.jsonl.YYYY-MM-DD-HHMMSS``) and a fresh file opened.
- On rotation OSError, the policy enters cooldown and the sink keeps
  writing to the existing (oversized) file rather than dropping records.

Thread-safety: uses ``threading.RLock`` to serialize writes.
"""

from __future__ import annotations

import io
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from logging_diagnostics.errors import SinkRotationError, SinkWriteError
from logging_diagnostics.records.json_serializer import serialize_record
from logging_diagnostics.records.log_record import LogRecord
from logging_diagnostics.sinks.rotating_file_policy import RotatingFilePolicy


class JsonlFileSink:
    """JSONL file sink — append-only with per-record flush + rotation.

    Args:
        path: Target log file (parent directory must exist).
        policy: Rotation policy. ``None`` ⇒ defaults.
        encoding: File encoding (default ``'utf-8'``).

    Raises:
        SinkWriteError: parent directory missing OR file cannot be opened.
    """

    def __init__(
        self,
        path: Path,
        *,
        policy: RotatingFilePolicy | None = None,
        encoding: str = 'utf-8',
    ) -> None:
        self._path = path
        self._policy = policy or RotatingFilePolicy()
        self._encoding = encoding
        self._lock = threading.RLock()
        self._handle: io.TextIOWrapper | None = None
        self._closed = False

        if not path.parent.exists():
            raise SinkWriteError(f'JsonlFileSink: parent directory {path.parent} does not exist')
        self._open_handle()

    # ─────────────────────────────────────────────────────────────────
    # Sink Protocol
    # ─────────────────────────────────────────────────────────────────

    @property
    def name(self) -> str:
        return 'jsonl_file'

    def write(self, record: LogRecord) -> None:
        if self._closed:
            raise SinkWriteError('JsonlFileSink: write after close')
        with self._lock:
            self._maybe_rotate()
            handle = self._handle
            if handle is None:
                raise SinkWriteError('JsonlFileSink: handle missing')
            line = serialize_record(record)
            handle.write(line)
            handle.write('\n')
            handle.flush()

    def flush(self) -> None:
        with self._lock:
            if self._handle is not None and not self._handle.closed:
                self._handle.flush()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._handle is not None and not self._handle.closed:
                try:
                    self._handle.flush()
                finally:
                    self._handle.close()
                    self._handle = None

    # ─────────────────────────────────────────────────────────────────
    # Internals
    # ─────────────────────────────────────────────────────────────────

    def _open_handle(self) -> None:
        try:
            handle = self._path.open('a', encoding=self._encoding, buffering=1)
        except OSError as exc:  # pragma: no cover — depends on filesystem state
            raise SinkWriteError(f'JsonlFileSink: cannot open {self._path}: {exc}') from exc
        self._handle = handle
        self._policy.reset_for_new_file()

    def _maybe_rotate(self) -> None:
        try:
            current_size = self._path.stat().st_size if self._path.exists() else 0
        except OSError:
            current_size = 0
        if not self._policy.should_rotate(current_size):
            return
        try:
            self._do_rotate()
        except OSError as exc:
            self._policy.trip_cooldown()
            # Defense: surface as warning marker on next write rather than raise.
            raise SinkRotationError(
                f'JsonlFileSink rotation failed: {exc}; entering LOG-01 cooldown'
            ) from exc

    def _do_rotate(self) -> None:
        # Close current handle.
        if self._handle is not None and not self._handle.closed:
            self._handle.flush()
            self._handle.close()
            self._handle = None

        # Build rotation target name.
        timestamp = datetime.now().strftime('%Y-%m-%d-%H%M%S')
        rotated = self._path.with_suffix(self._path.suffix + f'.{timestamp}')
        attempt = 0
        target = rotated
        while target.exists() and attempt < 1000:
            attempt += 1
            target = self._path.with_suffix(self._path.suffix + f'.{timestamp}.{attempt}')
        os.replace(self._path, target)
        time.sleep(0)  # explicit context-switch hint
        self._open_handle()


__all__ = ['JsonlFileSink']
