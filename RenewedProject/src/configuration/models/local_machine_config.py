"""``LocalMachineConfig`` + ``StartupPreference`` typed views.

Per Configuration Blueprint §6.1 (LocalMachineConfig store) + §17.3
(startup_manager split — Configuration owns ``StartupPreference``;
Lifecycle Phase 9 owns the OS Registry write).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from configuration.role.default_profiles import Role


class StartupPreference(BaseModel):
    """User preference for app auto-start.

    Per Manifest §4.8 split:
    - Configuration owns the preference data (this model).
    - Lifecycle Phase 9 reads preference + applies to HKCU\\Run Registry
      (frozen-only execution per current MAIN-11; quoted-path invariant
      preserved).
    """

    model_config = ConfigDict(frozen=True, strict=True)

    enabled: bool = Field(default=False, description='Auto-start on boot.')
    quoted_path: str | None = Field(
        default=None,
        description=(
            'Resolved at write-time by Lifecycle (always-quote path per '
            'MAIN-11 invariant). Configuration stores ``None`` and Lifecycle '
            'resolves at apply time.'
        ),
    )


class LocalMachineConfig(BaseModel):
    """Frozen typed view of per-machine local config.

    Stored in ``%LOCALAPPDATA%\\TrademarkMonitor\\local_config.json``
    (Windows) per Blueprint §6.1.

    Fields ALLOWED here (per Blueprint §6.1):
    - role + database connection (NOT password — secret).
    - server bind / client URL + fingerprint per role.
    - UI preferences (theme, start_on_boot, notifications_enabled_on_this_pc).
    - last_active_scope (UI singleton convenience).
    - window_geometry (per-window UI state).

    Fields FORBIDDEN here:
    - Secrets (token, DB password) — go to SecretProvider.
    - Shared settings (notification thresholds, backup retention) — go to
      Database storage.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    config_schema_version: int = Field(
        default=1,
        ge=1,
        description='Top-level schema version for migration tracking (Blueprint §15.1).',
    )
    role: Role = Field(description='Active deployment role.')
    first_run_completed: bool = Field(
        default=False,
        description='Sentinel set on full first-run completion (Blueprint §14.11).',
    )

    # Database connection (non-secret fields).
    database_host: str = Field(default='localhost', min_length=1)
    database_port: int = Field(default=5432, ge=1, le=65535)
    database_name: str = Field(default='trademark_monitor', min_length=1)
    database_user: str = Field(default='postgres', min_length=1)

    # Server (server role only — Optional)
    server_bind_host: str | None = Field(default=None)
    server_bind_port: int | None = Field(default=None, ge=1, le=65535)

    # Client (client role only — Optional)
    client_server_url: str | None = Field(default=None)
    client_fingerprint: str | None = Field(default=None)

    # UI preferences (per-machine).
    theme: str = Field(default='glassmorphism_light', min_length=1)
    notifications_enabled_on_this_pc: bool = Field(default=True)

    # Startup.
    startup_preference: StartupPreference = Field(default_factory=StartupPreference)

    # Last-known active scope (UI singleton convenience).
    last_active_scope: str = Field(default='trademarks', min_length=1)
