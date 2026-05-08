"""``FirstRunState`` enum — 7-state first-run state machine.

Per Configuration Blueprint §14 + Phase 2 02_decisions_log.md D-24.
"""

from __future__ import annotations

from enum import StrEnum


class FirstRunState(StrEnum):
    """7-state first-run state machine.

    Source: Phase 2 D-24 + Blueprint §14.

    Transitions:
    - NOT_STARTED → IN_PROGRESS (wizard begins capturing input).
    - IN_PROGRESS → VALIDATING (wizard submitted; Configuration validates).
    - VALIDATING → PERSISTING (validation passed; atomic save begins).
    - PERSISTING → COMPLETED (sentinel set; first_run_completed=True).
    - {IN_PROGRESS, VALIDATING, PERSISTING} → CANCELLED (user cancelled).
    - {VALIDATING, PERSISTING} → FAILED (validation / persistence failure).
    """

    NOT_STARTED = 'not_started'
    """No ``local_config.json`` OR ``first_run_completed=False``."""

    IN_PROGRESS = 'in_progress'
    """Wizard running, capturing input."""

    VALIDATING = 'validating'
    """Configuration runs full schema validation post-wizard."""

    PERSISTING = 'persisting'
    """Atomic save: LocalMachineConfig + secrets via SecretProvider."""

    COMPLETED = 'completed'
    """Sentinel ``first_run_completed=True`` set on full completion."""

    CANCELLED = 'cancelled'
    """User cancelled; no partial config persisted."""

    FAILED = 'failed'
    """Validation or persistence failure; rollback applied."""
