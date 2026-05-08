"""``SettingDefinition`` frozen dataclass — per-setting metadata.

Per Configuration Blueprint §5.1 (conceptual record).

Each entry includes:
- key (canonical dotted notation, e.g. ``database.pool_size``).
- type (Python type or Pydantic field type for typed coercion).
- default (or None for required-no-default).
- ownership (``LOCAL`` / ``SHARED`` / ``SECRET``).
- range / format (validation rules).
- requires_restart (apply on restart vs immediate).
- is_secret (masking policy).
- ui_visibility (hidden / readonly / editable).
- audit_policy (audit / audit_masked / no_audit).
- schema_version_introduced (for migration).
- schema_version_deprecated (for renames / removal).
- required_for_roles (per RoleProfile.required_settings).
- description (human-readable for docs / UI tooltip).
- validators (custom callables run on write).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from configuration.registry.ownership import Ownership


class UiVisibility(StrEnum):
    """How the setting appears (or doesn't) in UI forms.

    Source: Configuration Blueprint §5.1.
    """

    HIDDEN = 'hidden'
    """Not shown in UI at all (e.g. internal counters)."""

    READONLY = 'readonly'
    """Shown but not editable (e.g. ``date.excel_epoch_base`` per Blueprint §5.10.1
    where editing is forbidden in first impl).
    """

    EDITABLE = 'editable'
    """Shown and editable via ``ConfigWriteAPI``."""


class AuditPolicy(StrEnum):
    """Audit recording policy for changes to this setting.

    Source: Configuration Blueprint §5.1 + §16.12.
    """

    AUDIT = 'audit'
    """Record old + new values verbatim in audit log."""

    AUDIT_MASKED = 'audit_masked'
    """Record change occurred but mask values (used for secrets)."""

    NO_AUDIT = 'no_audit'
    """No audit row written (used for high-frequency in-process counters)."""


@dataclass(frozen=True, slots=True)
class SettingDefinition:
    """Per-setting metadata.

    Source: Configuration Blueprint §5.1.

    Notes:
    - ``default`` may be ``None`` for required-no-default settings.
    - ``range`` is an opaque object whose interpretation depends on ``type``
      (e.g. tuple ``(min, max)`` for numerics, frozenset for enums).
    - ``validators`` is a tuple of callables; each receives the candidate
      value and either returns it (possibly normalized) or raises
      ``ValueError`` / ``OutOfRangeError``.
    """

    key: str
    type: type
    default: Any
    ownership: Ownership
    description: str
    range: object | None = None
    format: str | None = None
    requires_restart: bool = False
    is_secret: bool = False
    ui_visibility: UiVisibility = UiVisibility.EDITABLE
    audit_policy: AuditPolicy = AuditPolicy.AUDIT
    schema_version_introduced: int = 1
    schema_version_deprecated: int | None = None
    required_for_roles: tuple[str, ...] = ()
    validators: tuple[Callable[[Any], Any], ...] = field(default_factory=tuple)
    is_required_for_role: bool = False
    """If True, plaintext PROHIBITED for this setting per Blueprint §3.6 + §7.6.
    Used by ``SecretProvider`` to decide whether dev-mode plaintext override
    is permissible (only allowed for non-required secrets).
    """
