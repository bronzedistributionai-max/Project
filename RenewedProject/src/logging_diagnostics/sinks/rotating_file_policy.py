"""``RotatingFilePolicy`` — size + time rotation with LOG-01 cooldown.

Per Phase 3 D-15 + Logging Blueprint §6.

Rotation triggers:
1. **Size**: file ≥ ``max_bytes`` (default 10 MiB).
2. **Time**: local-day boundary crossed since file was opened.

On rotation failure (``OSError``), enters a cooldown state for
``cooldown_seconds`` (default 60). During cooldown the policy reports
``should_rotate() → False`` to avoid thrash.

The policy is data-only — actual file rename happens in
``JsonlFileSink``. This separation lets us test rotation triggers
without touching the filesystem.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date


@dataclass(slots=True)
class RotatingFilePolicy:
    """Size + time rotation policy with LOG-01 cooldown.

    Args:
        max_bytes: Rotate after the file reaches this size (default 10 MiB).
        cooldown_seconds: After a rotation failure, suppress further
            rotation attempts for this duration (default 60s).
    """

    max_bytes: int = 10 * 1024 * 1024
    cooldown_seconds: float = 60.0

    # ── Internal state ───────────────────────────────────────────────
    _opened_on: date | None = field(default=None, repr=False)
    _cooldown_until: float = field(default=0.0, repr=False)

    def reset_for_new_file(self, today: date | None = None) -> None:
        """Mark the policy fresh — call after opening a new sink file."""
        self._opened_on = today or date.today()

    def should_rotate(self, current_size_bytes: int, *, now: float | None = None) -> bool:
        """Return True if the sink should rotate the underlying file.

        Args:
            current_size_bytes: Current size of the active file.
            now: Override clock (for tests). Defaults to ``time.monotonic``.
        """
        clock = now if now is not None else time.monotonic()
        if clock < self._cooldown_until:
            return False
        if current_size_bytes >= self.max_bytes:
            return True
        if self._opened_on is not None and date.today() > self._opened_on:
            return True
        return False

    def trip_cooldown(self, *, now: float | None = None) -> None:
        """Enter the LOG-01 cooldown after a rotation failure."""
        clock = now if now is not None else time.monotonic()
        self._cooldown_until = clock + self.cooldown_seconds

    @property
    def in_cooldown(self) -> bool:
        """Return True if currently within the LOG-01 cooldown window."""
        return time.monotonic() < self._cooldown_until


__all__ = ['RotatingFilePolicy']
