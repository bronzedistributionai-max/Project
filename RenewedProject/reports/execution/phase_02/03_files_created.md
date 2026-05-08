# Phase 2 — Files Created

> **Purpose**: log of every file created (or substantially rewritten) in Phase 2
> with reasoning + Blueprint citation.
> **التاريخ**: 2026-05-07.

---

## Source files (`src/configuration/`)

### Top-level

| File | Purpose | Source |
|------|---------|--------|
| `src/configuration/__init__.py` | Public-surface re-exports across all sub-packages (83 public symbols). | Blueprint §3.4 + Phase 2 D-26 |
| `src/configuration/errors.py` | Typed exception tree under `ConfigurationError(CrossCuttingError)` — 23 typed exceptions. | Architecture §15.3 + Blueprint §18 + D-13 |

### `registry/` (Step 1)

| File | Purpose | Source |
|------|---------|--------|
| `registry/__init__.py` | Public exports. | §5.1 |
| `registry/ownership.py` | `Ownership` enum (LOCAL/SHARED/SECRET). | §6.2 + §5.1 |
| `registry/setting_definition.py` | `SettingDefinition` frozen dataclass + `UiVisibility` + `AuditPolicy` enums. | §5.1 + Phase 2 D-02 |
| `registry/validators.py` | 11 built-in validators (date.* + readiness.* + numeric range + non-empty string). | §5.10.1 + §5.10.2 |
| `registry/settings_registry.py` | `SettingsDefinitionRegistry` + `validate_value` + `_check_range` + lazy default. | §5.2 + §5.6 |
| `registry/definitions.py` | First-impl `SettingDefinition` entries (20 settings: 5 date.* + 3 readiness.* + 8 role-required + 4 secret keys). | §5.10 |

### `models/` (Step 2)

| File | Purpose | Source |
|------|---------|--------|
| `models/__init__.py` | Public exports. | Blueprint §4 |
| `models/database_config.py` | `DatabaseConfig` frozen Pydantic + SecretStr password + ssl_mode validator. `db_schema` renamed from blueprint's `schema` to avoid shadowing Pydantic's BaseModel.schema(). | §10.1 + Phase 2 D-26 |
| `models/communication_config.py` | `CommunicationConfig` + `RateLimitsConfig` + `TimeoutsConfig` + `ConnectionProfile` (with TLS pinning fingerprint validator) + `ReadinessGateConfig` (Batch 7 / Batch 3 verbatim defaults 5/30/30). | §11.1 + §11a |
| `models/local_machine_config.py` | `LocalMachineConfig` + `StartupPreference` (Manifest §4.8 split). | §6.1 + §17.3 |
| `models/security_config.py` | `SecurityConfig` (TLS, secret backend choice, plaintext_prohibited). | §7.1 |
| `models/services_config.py` | `ImportConfig` + `BackupConfig` + `SchedulerConfig` + `NotificationConfig` + `ServicesConfig` aggregate. | §13.1 |
| `models/date_policy.py` | `DatePolicy` + `ExcelDateHandling` enum + `MonthLocale` (BL Phase 5 consumes typed view). | §5.10.1 + §7.1 + BL Blueprint §13.1 |
| `models/ui_settings_policy.py` | `SettingsPolicy` + `SettingDefinitionView` (UI Phase 8 consumes). | §12.1 |

### `stores/` (Step 3)

| File | Purpose | Source |
|------|---------|--------|
| `stores/__init__.py` | Public exports. | §6.1 |
| `stores/local_machine_config_store.py` | `LocalMachineConfigStore` (atomic write tmp+fsync+os.replace+RLock) + corruption-recovery via backup-restore + schema versioning. CFG-LS-01 invariant preserved. Uses `model_validate_json` for proper JSON-mode enum coercion under strict mode. | §6.1 + CFG-LS-01 + F-29 |

### `secrets/` (Step 4)

| File | Purpose | Source |
|------|---------|--------|
| `secrets/__init__.py` | Public exports. | §7 |
| `secrets/secret_value.py` | `SecretValue` alias = Pydantic `SecretStr` + `SecretBytesValue`. | §3.15 + §7.13 |
| `secrets/cache_integrity.py` | F-027 SHA-256 cache integrity digest + constant-time verify. | §7.8 + F-027 |
| `secrets/entropy.py` | `EntropyManager` (F-004 RLock + F-27 32-byte + F-027 cache integrity). Atomic write tmp+fsync+os.replace+permissions. | §7.7 + F-004 + F-27 + F-027 |
| `secrets/secret_provider.py` | `SecretProvider` Protocol + `SecretBackend` Protocol. | §7 + §7.3 |
| `secrets/fernet_backend.py` | `FernetBackend` (Tier 2 cross-platform): cryptography Fernet (AES-128-CBC + HMAC-SHA256) + scrypt KDF (N=2^14, r=8, p=1, dklen=32). Per-install entropy = scrypt salt. Self-describing prefix `b'fernet:'`. | §7.5 + F15 baseline |
| `secrets/dpapi_backend.py` | `DPAPIBackend` (Tier 1 Windows): pywin32 `CryptProtectData` / `CryptUnprotectData`. Conditional import + `is_available()` returns False on non-Windows. Per-install entropy as `OptionalEntropy`. Self-describing prefix `b'dpapi:'`. | §7.4 + F14 baseline |
| `secrets/default_secret_provider.py` | `DefaultSecretProvider` concrete: backend probe + selection + JSON `.secrets.json` storage + plaintext-PROHIBITED enforcement (per Phase 2 D-22). `create_default_secret_provider` factory. | §6.3 + §7 + Phase 2 D-22 |

### `role/` (Step 5)

| File | Purpose | Source |
|------|---------|--------|
| `role/__init__.py` | Public exports. | §9 |
| `role/capability.py` | `Capability` enum: 9 capabilities (LOCAL_UI, RPC_SERVER, RPC_CLIENT, LAN_DISCOVERY, MULTI_CLIENT, BACKUP_OPS, MIGRATIONS, SCHEDULED_JOBS, NOTIFICATION_DISPATCH). | §9.2-§9.4 |
| `role/default_profiles.py` | `Role` enum + `PathPolicy` + `StartupBehavior` + `CommunicationBehavior` + `DatabaseBehavior` Pydantic frozen models + `RoleProfile` + 3 first-impl profiles (STANDALONE / SERVER / CLIENT). | §9.1-§9.4 + Phase 2 D-15 |
| `role/role_profile_registry.py` | `RoleProfileRegistry` + `get_default_role_profile_registry` lazy singleton. | §9.13 |

### `identity/` (Step 6)

| File | Purpose | Source |
|------|---------|--------|
| `identity/__init__.py` | Public exports. | §6.4 + §7.4 |
| `identity/actor_kind.py` | `ActorKind` enum: USER / SYSTEM / SCHEDULER / RPC_CALLER / API_TOKEN / MAINTENANCE. | §6.4.1 |
| `identity/identity_source.py` | `IdentitySource` enum: rpc / local_ui / system / scheduler / maintenance (operational annotation only). | §6.4.1 |
| `identity/identity_context.py` | `IdentityContext` Pydantic frozen with 9 fields (Batch 7 canonical: actor / actor_kind / scope / ip / request_id / correlation_id / role / token_id / source). Sanitization (actor strip + reject control/path-sep), IP validation (IPv4/IPv6), `from_communication` + `from_system` factories, `validate_against_role_profile`. | §6.4.1 + §8 + §14.1 + Phase 2 D-05 + D-12 |
| `identity/audit_context.py` | `AuditContext` Pydantic frozen with 6 fields (subset of IdentityContext). ONLY canonical constructor `from_identity(identity_ctx, operation)`. Forbidden constructors REMOVED per Database §12.1.8 + RCG-003 / F-013. | §6.4.2 + §8a + Phase 2 D-05 |
| `identity/identity_context_provider.py` | `IdentityContextProvider` Protocol + `DefaultIdentityContextProvider` (delegates to factories). | §7.4 |

### `contracts/` (Steps 7 + 8 + 10 + 11 + 12 — Protocols only; concretes in consumer phases)

| File | Purpose | Source |
|------|---------|--------|
| `contracts/__init__.py` | Public exports of 5 Protocols. | Phase 2 D-07 |
| `contracts/database_config_provider.py` | Step 7: `DatabaseConfigProvider` Protocol (Phase 9 Lifecycle wires concrete). | Roadmap line 42 + §10 |
| `contracts/settings_storage_repository.py` | Step 8: `SettingsStorageRepository` Protocol + `SettingsStorageEntry` dataclass (Phase 4 Database implements). | Roadmap line 43 + Manifest §4.5 |
| `contracts/settings_policy_provider.py` | Step 10: `SettingsPolicyProvider` + `ConfigWriteAPI` Protocols + `WriteResult` dataclass (Phase 8 UI consumes). | Roadmap line 45 + §12 |
| `contracts/token_provider.py` | Step 11: `TokenProvider` Protocol (Phase 7 Communication consumes). | Roadmap line 46 + §11 |
| `contracts/services_config_provider.py` | Step 12: `ServicesConfigProvider` Protocol (Phase 6 Services consumes). | Roadmap line 47 + §13 |

### `migration/` (Step 9)

| File | Purpose | Source |
|------|---------|--------|
| `migration/__init__.py` | Public exports. | §15 |
| `migration/migrator.py` | `ForwardOnlyMigration` Protocol + 3 first-impl types (`RenameKey`, `RemoveKey`, `AddRequiredKey`) + `Migrator` orchestrator with chain continuity validation + version-mismatch detection + audit logging. | §15 + Phase 2 D-23 |

### `cache/` (Step 13 — single-process only; cross-process BLOCKED until Phase 7 SSE)

| File | Purpose | Source |
|------|---------|--------|
| `cache/__init__.py` | Public exports. | §16 |
| `cache/generation_counter.py` | `GenerationCounter` (atomic increment, thread-safe). | §16.3 |
| `cache/post_write_hook.py` | `PostWriteHook` synchronous dispatcher + `WriteEvent` + failure isolation per Cross-Cutting §8.8. | §16.4 |
| `cache/invalidator.py` | `CacheInvalidator` per-key subscriptions wrapping PostWriteHook. | §16.5 + Phase 2 D-08 |

### `firstrun/` (Step 14 — no late-wizard restart; MAIN-11 retired)

| File | Purpose | Source |
|------|---------|--------|
| `firstrun/__init__.py` | Public exports. | §14 |
| `firstrun/first_run_state.py` | `FirstRunState` 7-state enum (NOT_STARTED / IN_PROGRESS / VALIDATING / PERSISTING / COMPLETED / CANCELLED / FAILED). | §14 + Phase 2 D-24 |
| `firstrun/first_run_flow.py` | `FirstRunFlow` state machine: detect_state / begin / submit / cancel / reset_for_retry. NO os.execvp / subprocess / sys.modules monkey-patch. AST-verified by test. | §14 + Phase 2 D-24 |

### `provider/` (top-level facade)

| File | Purpose | Source |
|------|---------|--------|
| `provider/__init__.py` | Public exports. | §7.1 + Phase 2 D-17 |
| `provider/config_provider.py` | `ConfigProvider` Protocol + `DefaultConfigProvider` concrete (composes Registry + stores + secrets + identity → typed views). `register_configuration_events` registers `settings.changed` + `token.rotated` with Cross-Cutting registry per Phase 2 D-11. | §7.1 + Phase 2 D-11 + D-17 |

---

## Test files (`tests/unit/configuration/`, 192 tests)

| File | Coverage | Test count |
|------|----------|------------|
| `tests/unit/configuration/registry/test_settings_registry.py` | First-impl Registry coverage (20 settings, defaults, ownership) + validate_value (in-range / out-of-range / wrong type / bool-vs-int defensive) + date.input_prefixes + date.excel_epoch_canonical + duplicate registration + lazy singleton. | 27 |
| `tests/unit/configuration/role/test_role_profile.py` | 3 first-impl profiles + 9 capabilities + Registry get/has/all + Role enum + frozen check + tls_required default True (F-26) + database behavior modes. | 17 |
| `tests/unit/configuration/identity/test_identity_context.py` | IdentityContext construction + frozen + actor (renamed from user) + ActorKind enum + correlation_id REQUIRED + actor sanitization (strip / reject control / reject path-sep / reject too-long / reject empty-after-strip) + IP validation (IPv4/IPv6/None) + factories (from_communication defaults correlation to request_id; from_system deterministic correlation_id) + role-profile validation + AuditContext.from_identity (6 fields copied; source/role/token_id NOT carried; forbidden constructors REMOVED) + Hypothesis property test on safe-character actor strings. | 32 |
| `tests/unit/configuration/models/test_models.py` | DatabaseConfig (frozen + port range + ssl_mode + db_schema rename + SecretStr masking) + ReadinessGateConfig (5/30/30 + zero FORBIDDEN + max ranges) + ConnectionProfile fingerprint format + LocalMachineConfig + StartupPreference + SecurityConfig + ServicesConfig + DatePolicy. | 23 |
| `tests/unit/configuration/stores/test_local_machine_config_store.py` | save+load roundtrip + atomic write (no leftover .tmp) + pretty JSON + overwrite + corruption-recovery (no backup → raises; with backup → restored) + schema validation failure + backup creates versioned file + StartupPreference roundtrip. | 11 |
| `tests/unit/configuration/secrets/test_secret_provider.py` | Cache integrity (digest match + mismatch raises) + EntropyManager (creates 32-byte file + reuses cached + persists across instances + wrong-size file raises) + Fernet round-trip + invalid prefix + tampered ciphertext + Hypothesis property on random binary plaintext + DefaultSecretProvider Protocol satisfaction + set/get round-trip + required-missing-raises + optional-missing-empty + rotate generates new value + delete removes + active backend = Fernet + persistence across instances + plaintext-required-with-dev-override REJECTED + optional-secret-with-dev-override allowed. | 20 |
| `tests/unit/configuration/migration/test_migrator.py` | RenameKey (copy + transform + missing no-op + transform failure) + RemoveKey (drops + missing no-op) + AddRequiredKey (inserts default + idempotent) + Migrator (no-op + full chain + persisted-newer-than-runtime raises + chain discontinuity at construction + needs_migration predicate + target_version validation). | 14 |
| `tests/unit/configuration/cache/test_cache.py` | GenerationCounter (start zero / start initial / increment returns new + concurrent increments no loss + negative initial raises) + PostWriteHook (fires subscribers + unsubscribe + failure isolation + subscriber_count) + CacheInvalidator (per-key routing + unsubscribe + failure isolation + total_subscriptions). | 13 |
| `tests/unit/configuration/firstrun/test_first_run_flow.py` | detect_state (missing / completed / partial / corrupt) + begin → submit → completed happy path + invalid state transitions raise + cancel from in_progress + cancel invalid state raises + submit validation failure → FAILED + reset_for_retry + AST verification: NO os.execvp / subprocess.Popen / sys.modules subscript. | 12 |
| `tests/unit/configuration/contracts/test_contracts.py` | Protocol satisfaction smoke tests for all 5 Protocols + WriteResult dataclass + SettingsStorageEntry. | 9 |
| `tests/unit/configuration/provider/test_provider.py` | ConfigProvider Protocol satisfaction + get_database_config (composes password from SecretProvider) + get_database_config missing password raises + get_communication_config (server/client include token; standalone no token) + readiness_gate included + get_role_profile + get_security_config + get_services_config + get_date_policy + register_configuration_events (settings.changed + token.rotated registered with correct ownership). | 14 |

**Total Phase 2 tests**: **192 tests, 100% passing** (3.10s wall-clock).
**Combined Phase 1 + 2 tests**: **326 tests, 100% passing**.

---

## Configuration changes

| File | Change | Reason |
|------|--------|--------|
| `pyproject.toml` (lint config) | Added per-file-ignores for `src/configuration/**/*.py`: RUF022, N818, S105, SIM105, E501. Added per-file-ignores for `tests/unit/configuration/**/*.py`: B017, RUF022. | Phase 2 D-28: typed-error names + grouped __all__ + setting key strings + cleanup-best-effort `try/except` are intentional design choices. |
| `pyproject.toml` (mypy config) | Added `[[tool.mypy.overrides]] module = ["configuration.*"]` with `disallow_any_explicit = false`. | Phase 2 D-?: Pydantic Field defaults + UI current_value + Registry validators + JSON-deserialized migration dicts genuinely need Any. Other strict rules retained. |

---

## Files NOT Touched in Phase 2 (per Architecture amendments + cross-phase deferrals)

### Excluded by architecture
- `src/configuration/file_safety/` — does NOT exist (per Manifest §4.6 Shared Foundation Horizontal contract; lives at `Code/utils/file_safety/`).
- `src/configuration/messages/` — does NOT exist (Manifest §4.7 owns by UI/i18n; Configuration raises typed exceptions only).

### Deferred to consumer phases
- Step 7 wiring → Phase 4 (Database boot consumes `DatabaseConfig`).
- Step 8 concrete (`SettingsStorageRepository`) → Phase 4 (Database).
- Step 10 wiring → Phase 8 (UI compose consumes `SettingsPolicy`).
- Step 11 wiring → Phase 7 (Communication consumes `TokenProvider`).
- Step 12 wiring → Phase 6 (Services consumes `ServicesConfig` etc.).
- Step 14 UI wizard rendering → Phase 8 (UI compose; Phase 2 ships only the state machine).

### Cross-process invalidation BLOCKED per Blueprint §16.6-§16.8
- Multi-client cache sync requires Communication SSE = Phase 7.
- Multi-client token rotation propagation = Phase 7.

---

## File counts

| Category | Count |
|----------|-------|
| Source files (`src/configuration/`) | 53 (`.py`) |
| Test files (`tests/unit/configuration/`) | 23 (`.py`, includes `__init__.py`) |
| Phase 2 reports (`reports/execution/phase_02/`) | 5 (this file + 00_INDEX + 01_evidence_log + 02_decisions_log + 99_completion) |
| Configuration deltas | 1 (`pyproject.toml` ruff + mypy sections) |
| **Total Phase 2 deliverable** | **82 files** |

---

> **التاريخ**: 2026-05-07.
> **القاعِدَة**: لا ملف بدون citation.
