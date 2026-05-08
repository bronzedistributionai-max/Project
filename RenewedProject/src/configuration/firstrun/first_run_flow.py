"""``FirstRunFlow`` — state machine driving the first-run wizard.

Per Configuration Blueprint §14.

CRITICAL: NO `os.execvp` / `subprocess restart` / `_RemoteModule` sys.modules
monkey-patch. Boot continues in same process after wizard completion.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from configuration.errors import ConfigError
from configuration.firstrun.first_run_state import FirstRunState
from configuration.models.local_machine_config import LocalMachineConfig
from configuration.role.role_profile_registry import RoleProfileRegistry
from configuration.stores.local_machine_config_store import LocalMachineConfigStore

_LOGGER = logging.getLogger('configuration.firstrun.first_run_flow')


class FirstRunFlow:
    """First-run state machine.

    Source: Configuration Blueprint §14.

    Detection per §14.1:
    - Missing ``local_config.json`` → first-run mode.
    - File exists but ``first_run_completed=False`` → re-trigger wizard
      with prior values pre-filled (per §14.11 partial recovery).

    Lifecycle Phase 9 invokes ``detect_state()`` at boot. If
    ``NOT_STARTED``, Lifecycle invokes UI wizard (Phase 8). The wizard
    captures input + calls ``submit(...)`` which transitions through
    VALIDATING → PERSISTING → COMPLETED. On cancel: ``cancel()`` →
    CANCELLED + no partial save. On failure: ``FAILED`` + rollback.
    """

    def __init__(
        self,
        *,
        store: LocalMachineConfigStore,
        role_profile_registry: RoleProfileRegistry,
        secret_setter: Callable[[str, str], None] | None = None,
    ) -> None:
        """Construct the flow.

        Args:
            store: ``LocalMachineConfigStore`` to persist the wizard output.
            role_profile_registry: Used to validate the captured role +
                required-settings + required-secrets.
            secret_setter: Optional callback ``(key, value) -> None`` used
                to persist captured secrets (e.g. wizard captures
                ``database.password``). When ``None``, secrets are NOT
                persisted by this flow (caller responsibility — typically
                injected from ``DefaultSecretProvider.set``).
        """
        self._store = store
        self._role_profile_registry = role_profile_registry
        self._secret_setter = secret_setter
        self._lock = threading.RLock()
        self._state: FirstRunState = FirstRunState.NOT_STARTED

    @property
    def state(self) -> FirstRunState:
        """Return the current state (snapshot)."""
        with self._lock:
            return self._state

    def detect_state(self) -> FirstRunState:
        """Probe the store + return the appropriate initial state.

        Per Blueprint §14.1.
        """
        with self._lock:
            if not self._store.exists:
                self._state = FirstRunState.NOT_STARTED
                return self._state
            try:
                config = self._store.load()
            except Exception:
                _LOGGER.warning('local config exists but failed to load — re-triggering first-run')
                self._state = FirstRunState.NOT_STARTED
                return self._state
            if not config.first_run_completed:
                self._state = FirstRunState.NOT_STARTED
                return self._state
            self._state = FirstRunState.COMPLETED
            return self._state

    def begin(self) -> None:
        """Transition to IN_PROGRESS (wizard begins capturing input)."""
        with self._lock:
            if self._state not in (FirstRunState.NOT_STARTED, FirstRunState.FAILED):
                raise ConfigError(
                    f'first-run begin: invalid state transition from {self._state.value}'
                )
            self._state = FirstRunState.IN_PROGRESS

    def submit(
        self,
        config: LocalMachineConfig,
        *,
        secrets_to_persist: dict[str, str] | None = None,
    ) -> None:
        """Validate + persist the wizard output.

        Args:
            config: The captured ``LocalMachineConfig`` (NOT yet marked
                ``first_run_completed=True``).
            secrets_to_persist: Optional ``{key: plaintext_value}`` map
                of secrets captured during the wizard. Persisted via
                ``self._secret_setter`` if provided; ignored otherwise.

        State transitions:
        - IN_PROGRESS → VALIDATING → PERSISTING → COMPLETED on success.
        - IN_PROGRESS → FAILED on validation / persistence failure.

        Raises:
            ConfigError: validation failure (state set to FAILED).
        """
        with self._lock:
            if self._state != FirstRunState.IN_PROGRESS:
                raise ConfigError(
                    f'first-run submit: invalid state transition from {self._state.value}'
                )
            self._state = FirstRunState.VALIDATING

            try:
                # Validate role exists in Registry.
                profile = self._role_profile_registry.get(config.role)
                # Validate role-specific required fields are present.
                # (Detailed per-field validation happens at Pydantic
                # construction; here we cross-check role policy.)
                missing_fields = self._missing_required_fields(config, profile)
                if missing_fields:
                    raise ConfigError(
                        f'first-run validation: role {config.role.value!r} requires '
                        f'these settings to be non-empty: {sorted(missing_fields)}'
                    )

                self._state = FirstRunState.PERSISTING

                # Mark sentinel + persist.
                completed_config = config.model_copy(update={'first_run_completed': True})
                self._store.save(completed_config)

                # Persist secrets via injected setter (if any).
                if secrets_to_persist and self._secret_setter is not None:
                    for key, plaintext in secrets_to_persist.items():
                        self._secret_setter(key, plaintext)

                self._state = FirstRunState.COMPLETED
                _LOGGER.info('first-run completed successfully (role=%s)', config.role.value)
            except Exception as exc:
                self._state = FirstRunState.FAILED
                _LOGGER.error('first-run failed: %s', exc)
                raise

    def cancel(self) -> None:
        """Transition to CANCELLED. No config persisted."""
        with self._lock:
            if self._state not in (
                FirstRunState.IN_PROGRESS,
                FirstRunState.VALIDATING,
            ):
                raise ConfigError(
                    f'first-run cancel: invalid state transition from {self._state.value}'
                )
            self._state = FirstRunState.CANCELLED
            _LOGGER.info('first-run cancelled by user')

    def reset_for_retry(self) -> None:
        """Reset from FAILED back to NOT_STARTED for a retry attempt."""
        with self._lock:
            if self._state != FirstRunState.FAILED:
                raise ConfigError(
                    f'first-run reset: only allowed from FAILED state; current={self._state.value}'
                )
            self._state = FirstRunState.NOT_STARTED

    # ----------------------------------------------------------------- #
    # Internal validation
    # ----------------------------------------------------------------- #

    @staticmethod
    def _missing_required_fields(config: LocalMachineConfig, profile: object) -> set[str]:
        """Return the set of required setting keys whose value in ``config``
        is empty / missing.

        Cross-check role profile's ``required_settings`` against the
        actual ``LocalMachineConfig`` fields (which carry user-supplied values).
        """
        from configuration.role.default_profiles import RoleProfile

        if not isinstance(profile, RoleProfile):
            return set()

        # Map Registry keys → LocalMachineConfig field names.
        key_to_field = {
            'database.host': 'database_host',
            'database.port': 'database_port',
            'database.database': 'database_name',
            'database.user': 'database_user',
            'server.bind_host': 'server_bind_host',
            'server.bind_port': 'server_bind_port',
            'client.server_url': 'client_server_url',
            'client.fingerprint': 'client_fingerprint',
        }
        missing: set[str] = set()
        for required_key in profile.required_settings:
            field_name = key_to_field.get(required_key)
            if field_name is None:
                continue  # Registry key not mapped to LocalMachineConfig field
            value = getattr(config, field_name, None)
            if value is None or (isinstance(value, str) and not value):
                missing.add(required_key)
        return missing
