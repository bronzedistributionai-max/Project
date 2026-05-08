# Phase 2 — Configuration & Identity — Index

> **Status**: 🟡 IN PROGRESS (started 2026-05-07).
> **Source**: `roadmap/phases/phase_02_configuration_identity.md` + `layers/06_configuration_and_identity/future/00_*` + `01_*` (full read).
> **Goal**: Build Configuration foundation — `SettingsDefinitionRegistry` + typed config models (Pydantic v2) + `LocalMachineConfig` store + `SecretProvider` (DPAPI / Fernet) + `RoleProfile` + `IdentityContext`/`AuditContext` + Protocol contracts (Database/Storage/UI/Token/Services) + migration framework + cache invalidation + first-run flow.

---

## القاعِدَة الذَهَبية

> **كل شيء بدون دليل فهو باطل**.
> **كل قَرار = file:line citation أَو implicit inference مُعلَن**.
> **لا تَخمين. لا اعتِماد على الذاكرة.**

---

## Files in this Phase Folder

| File | Purpose |
|------|---------|
| `00_INDEX.md` | فهرس phase (هذا الملف). |
| `01_evidence_log.md` | ما قُرِئ من Configuration future + Manifest + baselines قبل التَنفيذ. |
| `02_decisions_log.md` | كل قَرار اتَّخَذتُه مع citation + reasoning. |
| `03_files_created.md` | log لكل ملف أُنشِئَ مع reasoning + citations. |
| `99_completion.md` | تقرير الإنجاز النهائي (10-section template). |

---

## Steps Map (per Configuration Blueprint §20.1)

| Blueprint Step | Phase 2 task | الحالة | Citation |
|----------------|---------------|---------|----------|
| 1 | `SettingsDefinitionRegistry` skeleton + first-impl entries (`date.*` + `readiness.*` + role-required + secret keys) | ⏳ | line 1996 |
| 2 | Typed config models (Pydantic v2): `DatabaseConfig` + `CommunicationConfig` + `LocalMachineConfig` + `ReadinessGateConfig` + `DatePolicy` + `RoleProfile` + `StartupPreference` + `SecurityConfig` | ⏳ | line 1997 |
| 3 | `LocalMachineConfig` store (atomic write + JSON + schema versioning) | ⏳ | line 1998 |
| 4 | `SecretProvider` (DPAPI primary + Fernet fallback + plaintext-prohibited) | ⏳ | line 1999 |
| 5 | `RoleProfile` registry (3 declarative profiles: standalone / server / client + capability flags) | ⏳ | line 2000 |
| 6 | `IdentityContext` + `AuditContext` + `IdentityContextProvider` (frozen Pydantic models) | ⏳ | line 2001 |
| 7 | `DatabaseConfig` injection contract (DTO only — Phase 4 wires) | ⏳ | line 2002 |
| 8 | `SettingsStorageRepository` Protocol contract (Phase 4 implements) | ⏳ | line 2003 |
| 9 | Config migration framework (forward-only + backup-before-migrate) | ⏳ | line 2004 |
| 10 | UI boundary contracts: `SettingsPolicy` + `ConfigWriteAPI` Protocols (Phase 8 consumes) | ⏳ | line 2005 |
| 11 | Communication token integration Protocol (Phase 7 consumes via injection) | ⏳ | line 2006 |
| 12 | Services config injection Protocols (Phase 6 consumes per-service config types) | ⏳ | line 2007 |
| 13 | Cache invalidation: synchronous post-write hooks + generation counters + per-cache subscriptions | ⏳ | line 2008 |
| 14 | First-run flow (no late-wizard restart per MAIN-11 retired) | ⏳ | line 2009 |
| 15 | Tests + static checks (per Blueprint §19 acceptance matrix) | ⏳ | line 2010 |

---

## Excluded from Phase 2 (per Blueprint amendments + cross-phase deferrals)

### Excluded (architecturally never)
- **Cross-process invalidation** — depends on Eventing primitive cross-process design (Open Question §23, Blueprint §16.6-§16.8). Eventing primitive in `shared_primitives/` from Phase 1 is in-process only. Cross-process propagation = future.
- **Enterprise vault integration** (HashiCorp / AWS Secrets Manager) — out of current scope (Open Question §23).
- **Cross-platform OS credential backend** (Linux libsecret / macOS Keychain) — Windows-only initial (Open Question §23 + Manifest §7.1).
- **Settings UI rendering** — UI owns; Phase 2 produces `SettingsPolicy` Protocol consumed by UI Phase 8.

### Deferred to consumer phases (Phase 4 / 6 / 7 / 8 / 9)
- **Step 7 Database wiring**: Phase 2 ships only the `DatabaseConfig` DTO. Lifecycle wiring + `database.initialize(DatabaseConfig)` = Phase 4 (Database) + Phase 9 (Lifecycle composition root).
- **Step 8 SettingsStorageRepository concrete**: Protocol only; SQLAlchemy/Alembic implementation = Phase 4.
- **Step 10 UI compose**: Protocol only; Qt-specific concrete = Phase 8.
- **Step 11 Communication consumer**: Communication subscribes via injected SecretProvider = Phase 7.
- **Step 12 Services consumer**: Services receive ServicesConfig via injection at Service init = Phase 6.

### Cross-process invalidation step blocked per Blueprint §16.6-§16.8
- Blueprint §16.6: «Multi-process scenario: server + multiple connected clients running concurrently. Server-side change must propagate to clients. Eventing primitive dependency».
- Blueprint §16.7: Configuration declares contract requirements for Eventing primitive but **does not design Eventing internally**. Phase 1 already shipped `EventPublisher` Protocol + `InProcessEventBus` (in-process). Cross-process is a Communication SSE concern (Phase 7).
- Phase 2 ships **Step 13 single-process invalidation only** (synchronous post-write hooks + generation counters). Cross-process subscriber wiring lands when Communication SSE bridging arrives in Phase 7.

---

## Coding-Time Dependencies (verified)

| Dependency | Source | Phase 2 use |
|------------|--------|-------------|
| Pydantic v2 ≥ 2.9 | baseline B6 | Typed config models, SecretStr, Field constraints, frozen models, field_validator |
| pydantic-settings ≥ 2.5 | baseline B7 | `BaseSettings` for env-driven config (server-side Sentry DSN, paths) |
| pywin32 ≥ 306 (Windows-only) | baseline F14 | DPAPI backend (`win32crypt.CryptProtectData` / `CryptUnprotectData`) — guarded by `sys.platform == 'win32'` |
| cryptography ≥ 42 | baseline F15 | Fernet (AES-128-CBC + HMAC-SHA256) + scrypt KDF + SHA-256 cache integrity (F-027) |
| Phase 1 Cross-Cutting primitives | Phase 1 | `EventPublisher` Protocol (cache invalidation events), `CrossCuttingError` typed exception base, `Result[T, E]` (Optional), `CorrelationContext` (used by `IdentityContext`) |
| Python 3.13 stdlib | Phase 0 | `pathlib.Path`, `json`, `secrets`, `hashlib`, `threading.RLock`, `os.replace`, `tempfile` |

---

## Architecturally-required Protocols (Step 7-12 = contracts only)

| # | Protocol | Owner | Concrete in |
|---|----------|-------|-------------|
| 7 | `DatabaseConfigProvider` (returns frozen `DatabaseConfig` DTO) | Configuration | Phase 9 (Lifecycle) constructs + injects |
| 8 | `SettingsStorageRepository` (key-value + generation counter) | Configuration declares; Database implements | Phase 4 (Database) |
| 10 | `SettingsPolicyProvider` + `ConfigWriteAPI` (UI-facing typed surface) | Configuration | Phase 8 (UI compose) consumes |
| 11 | `TokenProvider` (returns `bearer_token: SecretStr`) | Configuration | Phase 7 (Communication) consumes |
| 12 | `ServicesConfigProvider` (`ImportConfig` / `BackupConfig` / `SchedulerConfig` / `NotificationConfig`) | Configuration | Phase 6 (Services & Jobs) consumes |

---

## Sub-Package Layout (per Blueprint §5 + §6 + §7 + §8 + §9 + §10 + §11 + §12 + §13 + §14 + §15 + §16 + §17 + §18)

```
src/configuration/
├── __init__.py                               # Public Protocol surface re-exports
├── registry/                                  # Step 1: SettingsDefinitionRegistry
│   ├── __init__.py
│   ├── setting_definition.py                  # SettingDefinition frozen dataclass
│   ├── settings_registry.py                   # SettingsDefinitionRegistry concrete
│   ├── ownership.py                           # Ownership enum (local/shared/secret)
│   ├── validators.py                          # Built-in validators for date.* / readiness.*
│   └── definitions.py                         # First-impl SettingDefinition entries (§5.10.1 + §5.10.2)
├── models/                                    # Step 2: Typed config models
│   ├── __init__.py
│   ├── database_config.py                     # DatabaseConfig (Pydantic v2 frozen + SecretStr password)
│   ├── communication_config.py                # CommunicationConfig + ReadinessGateConfig + ConnectionProfile
│   ├── local_machine_config.py                # LocalMachineConfig + StartupPreference
│   ├── security_config.py                     # SecurityConfig + sensitive policy fields
│   ├── services_config.py                     # ImportConfig + BackupConfig + SchedulerConfig + NotificationConfig
│   ├── role_profile.py                        # RoleProfile + Role enum + Capability flags + PathPolicy + StartupBehavior + CommunicationBehavior + DatabaseBehavior
│   ├── date_policy.py                         # DatePolicy + ExcelDateHandling + MonthLocale (BL consumes)
│   └── ui_settings_policy.py                  # SettingsPolicy + SettingDefinitionView (UI consumes)
├── stores/                                    # Step 3: LocalMachineConfig store
│   ├── __init__.py
│   ├── local_machine_config_store.py          # JSON file backend + atomic write + RLock + CFG-LS-01
│   ├── storage_router.py                      # Routes by Registry ownership
│   └── errors.py                              # ConfigError, OutOfRangeError, etc.
├── secrets/                                   # Step 4: SecretProvider
│   ├── __init__.py
│   ├── secret_provider.py                     # SecretProvider Protocol
│   ├── secret_value.py                        # SecretValue type + masking
│   ├── dpapi_backend.py                       # Tier 1 — Windows-only, pywin32 DPAPI
│   ├── fernet_backend.py                      # Tier 2 — cross-platform, Fernet + scrypt KDF
│   ├── entropy.py                             # Per-install entropy (F-27 + F-004 lock)
│   ├── cache_integrity.py                     # SHA-256 cache integrity (F-027)
│   ├── default_secret_provider.py             # Concrete: backend probe + selection + plaintext-prohibited
│   └── errors.py                              # SecretUnavailableError, SecretCorruptedError, PlaintextRequiredSecretError
├── role/                                      # Step 5: RoleProfile registry
│   ├── __init__.py
│   ├── role_profile_registry.py               # RoleProfileRegistry + 3 first-impl profiles
│   ├── capability.py                          # Capability enum
│   └── default_profiles.py                    # Standalone / Server / Client RoleProfile instances
├── identity/                                  # Step 6: IdentityContext / AuditContext
│   ├── __init__.py
│   ├── actor_kind.py                          # ActorKind enum (USER/SYSTEM/SCHEDULER/RPC_CALLER/API_TOKEN)
│   ├── identity_source.py                     # IdentitySource enum (rpc/local_ui/system/scheduler/maintenance)
│   ├── identity_context.py                    # IdentityContext frozen Pydantic + factories
│   ├── audit_context.py                       # AuditContext frozen + AuditContext.from_identity (canonical)
│   └── identity_context_provider.py           # Provider Protocol + DefaultIdentityContextProvider
├── contracts/                                 # Steps 7 + 8 + 10 + 11 + 12: Protocols
│   ├── __init__.py
│   ├── database_config_provider.py            # Step 7: DatabaseConfigProvider Protocol
│   ├── settings_storage_repository.py         # Step 8: SettingsStorageRepository Protocol (Database impl)
│   ├── settings_policy_provider.py            # Step 10: SettingsPolicyProvider + ConfigWriteAPI Protocols
│   ├── token_provider.py                      # Step 11: TokenProvider Protocol
│   └── services_config_provider.py            # Step 12: ServicesConfigProvider Protocol
├── migration/                                 # Step 9: Config migration framework
│   ├── __init__.py
│   ├── schema_version.py                      # ConfigSchemaVersion type + version comparison
│   ├── migrator.py                            # Migrator + ForwardOnlyMigration interface
│   ├── backup.py                              # backup-before-migrate utilities
│   └── errors.py                              # MigrationFailedError, SchemaVersionMismatchError
├── cache/                                     # Step 13: Cache invalidation
│   ├── __init__.py
│   ├── generation_counter.py                  # GenerationCounter + atomic increment
│   ├── post_write_hook.py                     # PostWriteHook Protocol + dispatch
│   └── invalidator.py                         # CacheInvalidator + per-key subscriptions
├── firstrun/                                  # Step 14: First-run flow
│   ├── __init__.py
│   ├── first_run_flow.py                      # First-run state machine
│   └── first_run_state.py                     # First-run state + completion sentinel
├── provider/                                  # Top-level: ConfigProvider
│   ├── __init__.py
│   └── config_provider.py                     # Composes registry + stores + secrets + identity → typed views
└── errors.py                                  # Cross-cutting Configuration errors
```

---

## Universal Quality Gates (per `06_acceptance_gates.md`)

- ruff + ruff-format clean
- mypy --strict on `configuration/*` (per pyproject.toml strict packages)
- pytest passing (Hypothesis property tests on validators + entropy + path validation)
- pre-commit suite passing (12 hooks)

---

> **التاريخ**: 2026-05-07.
> **Phase**: 2 / 10.
> **التَنفيذ**: Executor (post Phase 1 user approval + roadmap alignment per Phase 1 D-31).
