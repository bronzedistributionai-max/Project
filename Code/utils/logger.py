"""Centralized logging setup for the application.

Responsibility: initialize the root logger once with:
  - RotatingFileHandler → app.log file (UTF-8, automatic rotation)
  - StreamHandler → console (development mode only)

Usage in main.py:
    from utils.logger import setup_logging
    setup_logging()

Usage in any other file:
    import logging
    logger = logging.getLogger(__name__)
    logger.info("message")
"""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from utils.helpers import BASE_DIR

# ─── Paths ──────────────────────────────────────────────
LOGS_DIR: Path = BASE_DIR / "logs"
LOG_PATH: Path = LOGS_DIR / "app.log"
RPC_LOG_PATH: Path = LOGS_DIR / "rpc.log"  # R2-6: separate RPC traffic log

# F-008 fix: removed module-level mkdir to avoid side effects on import.
# Directory creation is now inside setup_logging(), consistent with the
# pattern in utils/helpers.py (ensure_dirs called from main at startup).

# ─── Configuration constants ─────────────────────────────────────────
LOG_FORMAT: str = '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s'
# R6-14: include thread name in the RPC log so concurrent worker traces
# can be untangled. Keep app.log format unchanged for tooling compatibility.
RPC_LOG_FORMAT: str = (
    '%(asctime)s | %(levelname)-8s | %(threadName)-15s | %(name)s | %(message)s'
)
DATE_FORMAT: str = '%Y-%m-%d %H:%M:%S'
MAX_LOG_SIZE: int = 5 * 1024 * 1024     # 5 MB (app.log)
BACKUP_COUNT: int = 3
RPC_MAX_LOG_SIZE: int = 50 * 1024 * 1024  # 50 MB (rpc.log) — R2-6
RPC_BACKUP_COUNT: int = 10                # → ~550 MB total disk window

# Batch 08 / Snake.md 7.18: serialise ``setup_logging`` across threads.
# The legacy "if root_logger.handlers: return" check + subsequent
# ``addHandler`` calls are a race window. Two threads importing the
# logger concurrently (main + background worker during startup) could
# both pass the guard and each add a full handler set → every log
# line written twice, rotation triggered at half the intended size.
import threading as _threading
_setup_lock = _threading.Lock()

# MAIN-12 FIX (2026-04-17): our own idempotency flag so a third-party
# import that attached a root handler before setup_logging ran cannot
# cause us to skip installing app.log / rpc.log. Previously the guard
# was ``if root_logger.handlers: return`` — any transitively-imported
# library that called logging.basicConfig() first silently disabled
# our rotating file handlers, meaning "send us your app.log" requests
# got nothing back.
_logger_initialized: bool = False


# ─────────────────────────────────────────────────────────────────────────
# F-002 / F-003 unification (2026-04-22) — fail-loud startup policy
# ─────────────────────────────────────────────────────────────────────────
# ``ensure_dirs`` now aborts startup if a required data directory cannot
# be created (see ``utils.helpers.DataDirectoryError``). Pre-fix,
# ``setup_logging`` had two inconsistent failure modes for the same
# class of underlying problem:
#
#   1. ``LOGS_DIR.mkdir`` UNWRAPPED — any OSError propagated out of
#      ``main()`` uncaught. In ``console=False`` frozen builds, the
#      interpreter's default "print traceback to stderr" vanished into
#      a null stderr and the user saw the process silently die.
#
#   2. File handler creation WRAPPED in ``try/except`` that printed to
#      stderr and continued. In ``console=False`` frozen builds, stderr
#      is ``None`` so the print did nothing AND root_logger ended up
#      with zero handlers — the app ran completely blind.
#
# Both scenarios are the same "fail-silent startup corruption" pattern
# F-002 closed for ``ensure_dirs``. A unified policy applies here:
#
#   * LOGS_DIR creation failure → FATAL (``LoggingSetupError``).
#     Same rationale as ``ensure_dirs`` — if the filesystem refuses the
#     logs directory, downstream data / backups / staging will fail too.
#
#   * File-handler attachment failure WITH stderr available → degraded-
#     but-observable (the existing stderr-print + console-handler path
#     is retained). A transient AV lock on app.log is common and must
#     not kill the app; at worst the user loses file logs for one run
#     but still sees live console output.
#
#   * File-handler AND console-handler unavailable (frozen build with
#     locked app.log and no stderr) → FATAL. A blind app is a support
#     black hole; refuse to start.
#
# ``LoggingSetupError`` is a ``RuntimeError`` subclass (not ``OSError``)
# so upstream ``except OSError:`` handlers in unrelated code paths do
# not catch it by accident.
class LoggingSetupError(RuntimeError):
    """Raised by :func:`setup_logging` when a fatal setup step fails.

    ``kind`` values:
      * ``'logs_dir'`` — ``LOGS_DIR.mkdir`` failed; ``path`` names the
        directory, ``__cause__`` preserves the underlying OSError.
      * ``'no_handlers'`` — every handler attachment path raised AND
        ``sys.stderr`` was unavailable; the root logger ended up empty
        and the app would be blind.

    The caller (``main()``) branches on ``kind`` for the user-facing
    message; support can read ``LoggingSetupError`` in the stderr
    breadcrumb and know immediately which class of failure to chase.
    """

    def __init__(
        self, *, kind: str, path: Path | None = None,
        original: BaseException | None = None,
        reason: str | None = None,
    ) -> None:
        if kind == 'logs_dir' and path is not None and original is not None:
            msg = (
                f'Logs directory unusable ({path}): '
                f'{type(original).__name__}: {original}'
            )
        elif kind == 'no_handlers':
            msg = reason or (
                'No logging handler could be attached — the application '
                'would run blind to diagnostics.'
            )
        else:
            msg = f'Logging setup failed (kind={kind!r})'
        super().__init__(msg)
        self.kind = kind
        self.path = path


class _RetryRotatingFileHandler(RotatingFileHandler):
    """Batch 08 / Snake.md 7.17: retry ``doRollover`` on Windows when
    another process (Notepad, AV on-access scan, Windows Search
    indexer) has the log file open.

    Standard ``RotatingFileHandler.doRollover`` calls ``os.rename``
    which fails with ``PermissionError: [WinError 32]``. Python's
    logger then silently falls back to writing to the same file —
    rotation NEVER happens and the log grows past ``maxBytes``. We
    retry up to 5 times with 100 ms backoff, which handles the common
    transient case without making shutdown slow.
    """

    _MAX_ROLLOVER_RETRIES = 5
    _ROLLOVER_RETRY_DELAY = 0.1  # seconds
    # Cool-down after a failed rollover before we'll try again. Without
    # this, every subsequent ``emit`` re-enters ``doRollover`` (the file
    # is still over ``maxBytes``) and burns 5 retries × 100 ms — under
    # heavy logging that turns into a steady-state 500 rollover attempts
    # per second until the blocking process releases the lock.
    # LOG-01 FIX (2026-04-17): reduced from 60s to 10s. The old value
    # meant a brief AV scan (cleared in 2-3s) still suppressed rollover
    # for nearly a minute — during which a chatty process could add
    # hundreds of MB to the log file. 10s is short enough to recover
    # quickly, long enough that the retry loop (at ~0.5s total) does
    # not re-enter immediately, and matches the typical clear time of
    # every-day lock holders we've observed in production (Defender,
    # Explorer preview, open-in-notepad).
    _ROLLOVER_COOLDOWN_SECONDS = 10.0
    # LOG-01 FIX (2026-04-17): when the file has grown WELL past
    # ``maxBytes`` during the cooldown, an extra attempt is warranted
    # even if the cooldown has not expired — disk exhaustion protection.
    # We trigger an "emergency" rollover attempt once the file is
    # ``_EMERGENCY_ROLLOVER_MULTIPLIER``× its configured maxBytes.
    _EMERGENCY_ROLLOVER_MULTIPLIER = 3

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        # Monotonic timestamp before which ``shouldRollover`` will be
        # suppressed. 0.0 means "no cooldown active". We only mutate it
        # from the logging thread that owns ``emit``, so no extra lock
        # is needed beyond Python's logging handler-lock.
        self._rollover_cooldown_until: float = 0.0

    def shouldRollover(self, record) -> int:  # noqa: N802 — logging API
        """Suppress rollover attempts during the cool-down window so a
        persistently-locked file doesn't cause ``doRollover`` thrash on
        every emit. Outside the window we delegate to the parent so
        normal rotation resumes the moment the lock clears.

        LOG-01 FIX (2026-04-17): emergency override — if the log file
        has grown to ``_EMERGENCY_ROLLOVER_MULTIPLIER`` × ``maxBytes``
        even during the cooldown, allow one more attempt. This bounds
        disk growth during an extended lock without giving up the
        dampening entirely.
        """
        import os as _os
        import time as _t
        if _t.monotonic() < self._rollover_cooldown_until:
            try:
                _path = self.baseFilename
                if self.maxBytes > 0 and _path and _os.path.exists(_path):
                    _sz = _os.path.getsize(_path)
                    if _sz > self.maxBytes * self._EMERGENCY_ROLLOVER_MULTIPLIER:
                        # Reset the cooldown so super().doRollover()
                        # actually runs (without this the parent would
                        # still honour shouldRollover via our override).
                        self._rollover_cooldown_until = 0.0
                        return 1
            except Exception:
                # Size probe failures are non-fatal; fall through to the
                # normal cooldown behaviour.
                pass
            return 0
        return super().shouldRollover(record)

    def doRollover(self) -> None:  # noqa: N802 — logging API signature
        import time as _t
        last_exc: Exception | None = None
        for attempt in range(self._MAX_ROLLOVER_RETRIES):
            try:
                super().doRollover()
                # Success — clear any prior cooldown so rotation is
                # snappy again after a recovered lock.
                self._rollover_cooldown_until = 0.0
                return
            except PermissionError as exc:
                last_exc = exc
                _t.sleep(self._ROLLOVER_RETRY_DELAY * (attempt + 1))
            except Exception as exc:  # non-permission error: fail fast
                last_exc = exc
                break
        # Give up for now. Arm the cool-down so the next ``shouldRollover``
        # short-circuits instead of re-running the retry loop on every
        # log line. Log growth during the cool-down is the lesser of two
        # evils: under heavy load the alternative is a CPU burn that
        # slows the whole app while still not rotating.
        self._rollover_cooldown_until = _t.monotonic() + self._ROLLOVER_COOLDOWN_SECONDS
        if sys.stderr is not None:
            print(
                f'[LOGGER] doRollover failed after '
                f'{self._MAX_ROLLOVER_RETRIES} retries: {last_exc}. '
                f'Suppressing further rollover attempts for '
                f'{self._ROLLOVER_COOLDOWN_SECONDS:.0f}s; the log file '
                f'will grow past maxBytes until the lock clears.',
                file=sys.stderr,
            )


def setup_logging(level: int = logging.DEBUG) -> None:
    """Initialize the root logger with a file handler + console handler.

    Called once from main.py at startup.
    Safe for repeated calls (idempotent) — does not duplicate handlers.
    Args:
        level: root logger level (default: DEBUG).
               Handlers define their own levels:
               - file:    DEBUG  (logs everything)
               - console: INFO   (logs INFO and above)
    """
    # Batch 08 / Snake.md 7.18: take the module lock for the whole
    # init sequence so a concurrent caller races on the lock and
    # returns cleanly after the first thread finishes.
    with _setup_lock:
        _setup_logging_locked(level)


def _setup_logging_locked(level: int) -> None:
    global _logger_initialized
    # MAIN-12 FIX (2026-04-17): idempotency based on OUR sentinel, not
    # ``root_logger.handlers``. A third-party ``logging.basicConfig()``
    # call before us no longer silently disables app.log / rpc.log.
    if _logger_initialized:
        return
    root_logger = logging.getLogger()

    # F-008 fix: create logs directory here instead of at import time.
    # F-002/F-003 unification (2026-04-22): wrap in try/except so a
    # broken LOCALAPPDATA (read-only overlay, AV quarantine, disk full)
    # raises ``LoggingSetupError`` with ``kind='logs_dir'`` instead of
    # propagating a raw OSError out of main() and dying silently in a
    # frozen ``console=False`` build. The caller (``main()``) translates
    # this into a user-visible native MessageBox before ``sys.exit(1)``.
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
    except Exception as _logs_dir_exc:
        if sys.stderr is not None:
            print(
                f'[LOGGER SETUP] Failed to create logs directory '
                f'{LOGS_DIR}: {_logs_dir_exc}',
                file=sys.stderr,
            )
        raise LoggingSetupError(
            kind='logs_dir', path=LOGS_DIR, original=_logs_dir_exc,
        ) from _logs_dir_exc

    root_logger.setLevel(level)

    # ── Silence noisy third-party loggers ──
    # PIL logs 30+ DEBUG messages on import (one per image plugin).
    # This fills the log file with noise and accelerates rotation.
    logging.getLogger('PIL').setLevel(logging.WARNING)

    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)

    # ── File Handler — always present ──
    try:
        # Batch 08 / Snake.md 7.17: use the retrying handler so a
        # transient lock on app.log (Notepad tail, Defender scan)
        # doesn't silently stop rotation.
        file_handler = _RetryRotatingFileHandler(
            LOG_PATH,
            maxBytes=MAX_LOG_SIZE,
            backupCount=BACKUP_COUNT,
            encoding='utf-8',
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
    except Exception as e:
        # If creating the log file fails (permissions, full disk)
        # → log to stderr and do not stop the application
        if sys.stderr is not None:
            print(f'[LOGGER SETUP] Failed to create file handler: {e}',
                  file=sys.stderr)

    # ── R2-6: Dedicated RPC Handler ─────────────────────────────────
    # The 'rpc' logger is used by server/rpc_app.py and modules/api_client.py
    # for request/response traces. It has a much larger rotation window
    # because LAN traffic at 10 users can produce ~50 MB/day at INFO level.
    # Default level is WARNING — set RPC_LOG_LEVEL=info in the environment
    # (or rpc_log_level in app_config.json) for finer-grained capture.
    try:
        import os
        rpc_level_name = os.environ.get('RPC_LOG_LEVEL', 'WARNING').upper()
        rpc_level = getattr(logging, rpc_level_name, logging.WARNING)
        # Batch 08 / Snake.md 7.17: retrying handler for rpc.log too.
        rpc_handler = _RetryRotatingFileHandler(
            RPC_LOG_PATH,
            maxBytes=RPC_MAX_LOG_SIZE,
            backupCount=RPC_BACKUP_COUNT,
            encoding='utf-8',
        )
        rpc_handler.setLevel(rpc_level)
        rpc_handler.setFormatter(logging.Formatter(RPC_LOG_FORMAT, datefmt=DATE_FORMAT))
        rpc_logger = logging.getLogger('rpc')
        rpc_logger.setLevel(rpc_level)
        rpc_logger.addHandler(rpc_handler)
        # Don't propagate to root — keeps app.log free of RPC noise.
        rpc_logger.propagate = False
    except Exception as e:
        if sys.stderr is not None:
            print(f'[LOGGER SETUP] Failed to create RPC handler: {e}',
                  file=sys.stderr)

    # ── Console Handler — only if console exists (not --noconsole) ──
    if sys.stderr is not None:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(formatter)
        root_logger.addHandler(console_handler)

    # ─────────────────────────────────────────────────────────────────
    # F-002/F-003 unification (2026-04-22) — "at least one observable
    # handler" invariant.
    # ─────────────────────────────────────────────────────────────────
    # By this point either (a) file_handler succeeded and is attached,
    # (b) it failed but stderr is available so console_handler picked
    # up the slack, or (c) BOTH failed — typically a ``console=False``
    # frozen build (``sys.stderr is None``) with ``app.log`` locked by
    # AV. In case (c) ``root_logger.handlers`` is empty; every
    # subsequent ``logger.info/warning/critical`` silently evaporates
    # and support has zero trace of whatever goes wrong next. Refuse
    # to continue: better to abort startup with a visible error than
    # to run blind.
    #
    # Note we check ROOT logger handlers only — the ``rpc`` logger
    # has ``propagate=False`` and serves a different purpose. A
    # working rpc handler does NOT compensate for a dead root.
    if not root_logger.handlers:
        raise LoggingSetupError(
            kind='no_handlers',
            reason=(
                'All logging handlers failed to initialise (file '
                'handler raised AND stderr is unavailable). The app '
                'would run blind to diagnostics — refusing to start.'
            ),
        )

    # MAIN-12 FIX: latch our sentinel at the END so a mid-init exception
    # leaves the flag False and the next call retries installation.
    _logger_initialized = True  # noqa: F841 — module-level via closure below

    # Update module global (nonlocal via globals dict).
    globals()['_logger_initialized'] = True


def get_logger(name: str) -> logging.Logger:
    """Return a logger with a specified name — shortcut for logging.getLogger.

    Single central point — any file can use this function
    or logging.getLogger directly. Both patterns work.

    Args:
        name: logger name (usually __name__).

    Returns:
        logging.Logger instance.
    """
    return logging.getLogger(name)


def get_log_size_info() -> dict:
    """Return current log file size and configuration limits.

    Used by the Settings window to display log storage usage
    to the user and warn when approaching the rotation threshold.

    Returns:
        dict with keys:
            current_bytes: int — current app.log file size (0 if missing).
            max_bytes: int — MAX_LOG_SIZE rotation threshold.
            backup_count: int — number of backup files kept.
            total_max_bytes: int — worst-case total disk usage.
            usage_percent: float — current_bytes / max_bytes * 100.
            log_path: str — absolute path to the log file.
    """
    try:
        current = LOG_PATH.stat().st_size if LOG_PATH.exists() else 0
    except OSError:
        current = 0

    total_max = MAX_LOG_SIZE * (1 + BACKUP_COUNT)
    pct = (current / MAX_LOG_SIZE * 100) if MAX_LOG_SIZE > 0 else 0.0

    return {
        'current_bytes': current,
        'max_bytes': MAX_LOG_SIZE,
        'backup_count': BACKUP_COUNT,
        'total_max_bytes': total_max,
        'usage_percent': round(pct, 1),
        'log_path': str(LOG_PATH),
    }