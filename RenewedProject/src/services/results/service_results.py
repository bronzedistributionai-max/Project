"""Service result envelopes (Phase 6 Step 1).

Per Services & Jobs Implementation Blueprint §28 Step 1 + Architecture §2.

A ``ServiceResult[T]`` is one of:

- ``ServiceSuccess[T]`` — successful with a typed value + optional warnings.
- ``ServiceFailure`` — failed with a single ``ServiceError`` + optional partial
  diagnostics + optional warnings.

Warnings (``ServiceWarning``) are non-fatal hints surfaced alongside either
success or failure. They are i18n-friendly: stable code + human message.

Service results are returned across the Application-Service boundary; the
caller (Lifecycle / UI / Job runner) inspects them and never re-raises raw
exceptions across the boundary.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from dataclasses import field as _dc_field

from services.results.service_errors import ServiceError


@_dc(frozen=True, slots=True)
class ServiceWarning:
    """Non-fatal warning envelope.

    Attributes:
        code: Stable warning code (snake_case ``'group.subcode'``).
        message: Human-readable message.
        field: Optional field name the warning relates to (for fixable hints).
    """

    code: str
    message: str
    field: str | None = None


@_dc(frozen=True, slots=True)
class ServiceSuccess[T]:
    """Successful service result.

    Attributes:
        value: The typed payload of the success.
        warnings: Optional non-fatal warnings surfaced alongside success.
    """

    value: T
    warnings: tuple[ServiceWarning, ...] = ()

    @property
    def is_success(self) -> bool:
        """True for ``ServiceSuccess``; False for ``ServiceFailure``."""
        return True

    @property
    def is_failure(self) -> bool:
        """False for ``ServiceSuccess``; True for ``ServiceFailure``."""
        return False


@_dc(frozen=True, slots=True)
class ServiceFailure:
    """Failed service result.

    Attributes:
        error: Primary error.
        warnings: Non-fatal warnings emitted before the failure.
        partial: Optional partial-progress payload (e.g. import partial-batch
            commit count) — useful for diagnostics.
    """

    error: ServiceError
    warnings: tuple[ServiceWarning, ...] = ()
    partial: dict[str, object] = _dc_field(default_factory=dict)

    @property
    def is_success(self) -> bool:
        """False for ``ServiceFailure``."""
        return False

    @property
    def is_failure(self) -> bool:
        """True for ``ServiceFailure``."""
        return True


# Discriminated union — Application Services always return
# ``ServiceResult[T]``. Callers pattern-match via the ``is_success``
# property or via runtime ``isinstance`` checks.
type ServiceResult[T] = ServiceSuccess[T] | ServiceFailure


__all__ = [
    'ServiceFailure',
    'ServiceResult',
    'ServiceSuccess',
    'ServiceWarning',
]
