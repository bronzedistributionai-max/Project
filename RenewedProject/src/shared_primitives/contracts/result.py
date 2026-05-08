"""Generic ``Result[T, E]`` typed dataclass.

Per `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` (amendment 6)
+ `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §3.7` (typed
input/output contracts).

Used by:
- ``RetryExecutor.execute`` returns ``RetryResult`` which embeds ``Result[T, E]``.
- Application Services may return ``Result[Output, ApplicationError]``.

Forbidden alternatives:
- raw tuples ``(value, error)`` — loses type safety and isinstance dispatch.
- exceptions for ALL error paths — high cost on the happy path; better suited
  for unexpected failures.

NOT a replacement for typed exceptions — both coexist:
- Use ``Result[T, E]`` when the caller routinely branches on success/failure.
- Use typed exceptions for genuinely exceptional / unrecoverable situations.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Success[T]:
    """Successful result variant carrying ``value: T``."""

    value: T

    def is_success(self) -> bool:
        """Return True. Always."""
        return True

    def is_failure(self) -> bool:
        """Return False. Always."""
        return False


@dataclass(frozen=True, slots=True)
class Failure[E]:
    """Failure result variant carrying ``error: E``."""

    error: E

    def is_success(self) -> bool:
        """Return False. Always."""
        return False

    def is_failure(self) -> bool:
        """Return True. Always."""
        return True


# Discriminated union of Success | Failure (PEP 695 type alias).
type Result[T, E] = Success[T] | Failure[E]
