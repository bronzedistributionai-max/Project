# Phase 2 — Decisions Log

> **Purpose**: كل قَرار مُتَّخَذ في Phase 2 مع citation + reasoning.
> **القاعِدَة**: لا قَرار بدون مَصدَر صَريح أَو implicit inference مُعلَن.
> **التاريخ**: 2026-05-07.

---

## Decision Catalog

### D-01 — Pydantic v2 + pydantic-settings the typed config stack

**Decision**: All typed config models = Pydantic v2 `BaseModel` (frozen for immutables) + `SecretStr` for secrets + `Field(...)` for constraints + `field_validator` for custom validation. `BaseSettings` from `pydantic-settings` ONLY for environment-driven config (server-side env var loading, `.env` files).

**Source**:
- Configuration Blueprint §4.1: «Pydantic v2 typed models for config objects + Pydantic Settings for environment-aware loading + custom Registry layer».
- Configuration Blueprint §4.4 coding rules 1-9.
- Baseline B6 (`pydantic >= 2.9, <3.0`).
- Baseline B7 (`pydantic-settings >= 2.5, <3.0`).

**Forbidden** (Blueprint §4.4 + B6):
- ❌ Pydantic v1 patterns: `@validator`, `@root_validator`, `class Config:`.
- ❌ `from pydantic.v1 import ...`.
- ❌ `from pydantic import BaseSettings` (must use `from pydantic_settings import BaseSettings`).

**Risk**: Pydantic v2 binary size ~3MB; mitigated by accepting for desktop deployment.

---

### D-02 — `SettingsDefinitionRegistry` is the SINGLE source of truth for setting metadata

**Decision**: Registry stores: key + type + default + ownership (`local`/`shared`/`secret`) + range + format + `requires_restart` + `is_secret` + `ui_visibility` + `audit_policy` + `schema_version_introduced` + `schema_version_deprecated` + `required_for_roles` + `description` + `validators`.

**Source**:
- Architecture §5 row 4 + §6.1 + §7.2 (Registry shape).
- Blueprint §5.1 conceptual SettingDefinition.
- Blueprint §5.10 first-impl entries.

**Forbidden** (Blueprint §3.2-§3.3 + §5.8):
- ❌ Hardcoded `DEFAULT_X = ...` constants outside Registry.
- ❌ DB CHECK constraints written by hand (must be generated from Registry).
- ❌ UI hardcoded form-default values.

---

### D-03 — Three Storage backends with strict ownership boundary

**Decision**: Three storage backends, routed by Registry's `ownership` field:

| Ownership | Backend | Phase 2 deliverable |
|-----------|---------|---------------------|
| `local` | `LocalMachineConfig` JSON file (atomic write + RLock) | ✅ Concrete |
| `shared` | `SettingsStorageRepository` Protocol (Database storage) | ⏳ Protocol only (Database Phase 4 implements) |
| `secret` | `SecretProvider` (DPAPI / Fernet) | ✅ Concrete (DPAPI Windows + Fernet cross-platform) |

**Source**:
- Architecture §6.2 + §12 (storage split).
- Blueprint §6 (full storage blueprint) + §6.4 (Storage Router).

**Routing logic** (Blueprint §6.4):
```
ConfigWriteAPI.set(key, value):
  definition = Registry.lookup(key)
  if not definition: raise UndefinedSettingError(key)
  validate(value) against definition.range/type/validators
  if invalid: raise ValidationError
  match definition.ownership:
    case 'local': LocalMachineConfigStore.set(key, value)
    case 'shared': SettingsStorageRepository.set(key, value)
    case 'secret': SecretProvider.set(key, value)
  publish_change_event(key, definition)
```

---

### D-04 — `SecretProvider` 3-tier with plaintext PROHIBITED for required secrets

**Decision**: SecretProvider probes backends at boot in priority order. First available = selected. Required secrets fail-closed if no backend available.

| Tier | Backend | Source |
|------|---------|--------|
| 1 | DPAPI (pywin32) — Windows-only | Architecture §6.3 + §13.4 + Blueprint §6.3 + §7.4 |
| 2 | Fernet (AES-128-CBC + HMAC-SHA256) + scrypt KDF — cross-platform | Blueprint §6.3 + §7.5 |
| 3 | **PROHIBITED for required secrets** | Architecture §6.3 + Blueprint §3.6 + §6.3 + §7.6 |

**Critical invariants preserved**:
- F-004 entropy lock invariant — CRITICAL, DO NOT loosen.
- F-27 per-install entropy file (32-byte) at `%LOCALAPPDATA%\TrademarkMonitor\.secret_entropy.bin`.
- F-027 SHA-256 cache integrity check on every secret access.
- MAIN-14 plaintext token validation post-decrypt (≥ 32 chars).
- CFG-SEC-01 sentry user salt per-install entropy invariant.

**Dev-mode plaintext override** (Blueprint §6.3 + §7.6):
- `TRADEM_ALLOW_PLAINTEXT_SECRETS=1` env var + non-frozen build + non-required + audit log entry → permitted with WARNING.
- Frozen build always rejects (mirrors current SHOW-SPY frozen check).
- Required secrets always reject plaintext regardless of env var.

---

### D-05 — `IdentityContext` + `AuditContext` Pydantic frozen with Batch 7 canonical shape

**Decision**: Implement `IdentityContext` Pydantic `BaseModel` with `frozen=True` containing Batch 7 canonical fields (`actor` / `actor_kind` / `scope` / `ip` / `request_id` / `correlation_id` / `role` / `token_id` / `source`). Implement `AuditContext` as the immutable subset (`actor` / `actor_kind` / `ip` / `scope` / `correlation_id` / `request_id`). The ONLY canonical constructor for `AuditContext` is `AuditContext.from_identity(identity_ctx, operation: str)`.

**Source**:
- Architecture §6.4 (full canonical) + §7.4.
- Blueprint §8 (IdentityContext) + §8a (AuditContext).
- Manifest §4.12 (Configuration owns typed identity / audit dataclasses).

**Forbidden** (Blueprint §8a.5 + §8.12 + RCG-003 / F-013):
- ❌ Field name `user` (renamed to `actor` per Batch 7 / Database §12.1.8 audit alignment).
- ❌ `AuditContext.from_communication_context()` — REMOVED.
- ❌ `AuditContext.from_context_var()` — REMOVED.
- ❌ Direct `AuditContext(...)` construction inside Database / Repository / BL / UI.
- ❌ Best-effort fabrication (`AuditContext(actor='User', ip=None, ...)`) — fail-close instead.

**ContextVar discipline** (Architecture §6.4.4 + Blueprint §8.11):
- ContextVars allowed ONLY at:
  1. Communication request middleware (transitional shims for current `history_db.current_user` / `current_ip` callers).
  2. Logging correlation adapter (correlation_id read for log-line enrichment).
- Forbidden in Database / Services / BL / UI code.

---

### D-06 — `RoleProfile` declarative registry with 3 first-impl profiles

**Decision**: Declarative `RoleProfile` Pydantic frozen model. 3 first-impl profiles (Standalone / Server / Client) declared as constants. Each profile carries: `required_settings` + `required_secrets` + `path_policy` + `startup_behavior` + `communication_behavior` + `database_behavior` + `allowed_scopes` + `capabilities`.

**Source**:
- Architecture §6.5 + §9 + §14.
- Blueprint §9 full RoleProfile blueprint (§9.1-§9.16).

**Forbidden** (Blueprint §9.15 + §3.7):
- ❌ Hardcoded `_REQUIRED_BY_ROLE` dict (current pattern). Registry-driven.
- ❌ Hardcoded `_PATH_FIELDS_BY_ROLE`. PathPolicy-driven.
- ❌ Scattered `if role == 'X'` checks. Capability-flag-driven.

---

### D-07 — Step 7 / 8 / 10 / 11 / 12 Protocols defined; concretes deferred to consumer phases

**Decision**: Phase 2 ships Protocol contracts ONLY for cross-layer integration. Concrete implementations live in consumer phases:

| Step | Protocol | Concrete location |
|------|----------|-------------------|
| 7 | `DatabaseConfigProvider` (returns `DatabaseConfig` DTO) | Phase 9 (Lifecycle composition root constructs + injects) |
| 8 | `SettingsStorageRepository` | Phase 4 (Database) |
| 10 | `SettingsPolicyProvider` + `ConfigWriteAPI` | Phase 8 (UI compose) |
| 11 | `TokenProvider` (returns `bearer_token: SecretStr`) | Phase 7 (Communication) |
| 12 | `ServicesConfigProvider` | Phase 6 (Services & Jobs) |

**Source**: Roadmap `phase_02_configuration_identity.md` line 42-47 + Blueprint §10-§13.

**Why post-phase deferral**: Phase 2 cannot ship concrete `DatabaseConfigProvider` because Phase 4 hasn't built Database yet. Phase 2 cannot ship UI form rendering because Phase 8 owns Qt. The Protocols allow Phase 2 to define the boundary contract; consumers wire concretes when their phases land.

---

### D-08 — Step 13 single-process cache invalidation only; cross-process BLOCKED

**Decision**: Phase 2 implements synchronous post-write hooks + generation counters (single-process). Cross-process invalidation (multi-client cache sync, multi-client token rotation propagation) is BLOCKED until Communication SSE bridging in Phase 7.

**Source**:
- Architecture §16.5 + §16.6.
- Blueprint §16.6-§16.8 («What is BLOCKED until Eventing designed»).
- Blueprint Review Note 3 «Single-process coding boundary».
- Phase 1 Cross-Cutting `InProcessEventBus` is in-process only; cross-process is Communication SSE bridging.

**Phase 2 deliverable for Step 13**:
- `GenerationCounter` (atomic increment per storage backend).
- `PostWriteHook` Protocol + dispatcher (synchronous, fires after commit, before write returns).
- `CacheInvalidator` (in-process subscribers).
- Publishes `EventNames.SETTINGS_CHANGED` via injected `EventPublisher` (Phase 1) for in-process subscribers.

**What Phase 7 (Communication) adds later**: SSE producer subscribes to local events with `is_cross_process=True`, transports to clients, clients re-publish via local InProcessEventBus.

---

### D-09 — Storage location: `%LOCALAPPDATA%\TrademarkMonitor\local_config.json` (Windows path; cross-platform via `os.environ.get('LOCALAPPDATA')` fallback to `~/.config/TrademarkMonitor/`)

**Decision**: `LocalMachineConfigStore` writes to:
- Windows: `%LOCALAPPDATA%\TrademarkMonitor\local_config.json` (per Blueprint §6.1 line 482, current pattern preserved).
- Cross-platform fallback (for tests + future Linux/Mac): `~/.config/TrademarkMonitor/local_config.json`.

**Atomic write strategy** (Blueprint §6.1 + CFG-LS-01):
1. Write to `local_config.json.tmp`.
2. `os.fsync(fd)`.
3. `os.replace(tmp_path, final_path)`.
4. Single `RLock` per file.

**Backup strategy** (Blueprint §6.1):
- Pre-migration: copy current file to `local_config.json.backup-v{N}`.
- On corruption detected at load: attempt restore from latest backup.

**Source**: Blueprint §6.1 + CFG-LS-01 invariant (renamed from F-008 per Batch 13 / F-026).

---

### D-10 — Per-install entropy file at `%LOCALAPPDATA%\TrademarkMonitor\.secret_entropy.bin` with F-004 + F-27 + F-027 invariants

**Decision**: Per-install entropy file:
- Path: `%LOCALAPPDATA%\TrademarkMonitor\.secret_entropy.bin`.
- Size: 32-byte (F-27 invariant).
- Permissions: user-only ACL (Windows DACL).
- F-004 entropy lock: read + create-if-missing under single lock — CRITICAL, DO NOT loosen.
- F-027 cache integrity: SHA-256 hash of cached entropy verified on every secret access.

**Source**: Blueprint §7.7 + §7.8 + Architecture §6.3.

---

### D-11 — `EventPublisher` injected; SETTINGS_CHANGED event published post-commit per change

**Decision**: `ConfigWriteAPI` accepts injected `EventPublisher` (Phase 1 Protocol). On every successful write:
1. Storage commit fires synchronous post-write hook (in-process subscribers update cache).
2. `ConfigWriteAPI.set` publishes `EventNames.SETTINGS_CHANGED` with payload `{generation: int, key: str}`.
3. Cross-process subscribers (Phase 7+) bridge via SSE.

**Payload**:
```python
@dataclass(frozen=True)
class SettingsChangedPayload:
    generation: int
    key: str
    ownership: Literal['local', 'shared', 'secret']  # routing hint for subscribers
```

**Source**: Blueprint §16.4 + §16.9 + Architecture §16.4-§16.5 + Phase 1 EventNames.SETTINGS_CHANGED constant.

**Note**: Phase 2 does NOT register the `settings.changed` EventDefinition with Cross-Cutting registry — that's Configuration's responsibility per Architecture §6.6 (operational namespaces). Phase 2 will register it via `register_layer_events(registry, [SETTINGS_CHANGED_DEF])` at Configuration bootstrap (called from Phase 9 Lifecycle).

---

### D-12 — `IdentityContext.from_communication(headers)` + `IdentityContext.from_system(scope, job_name, run_id)` factories

**Decision**: Provide two factory class-methods on `IdentityContext`:

```python
@classmethod
def from_communication(cls, *, actor: str, actor_kind: ActorKind, scope: str,
                        ip: str | None, request_id: str | None, correlation_id: str | None,
                        role: Role, token_id: str | None = None) -> IdentityContext: ...

@classmethod
def from_system(cls, *, scope: str, job_name: str, run_id: str, role: Role,
                actor_kind: ActorKind = ActorKind.SYSTEM) -> IdentityContext: ...
    # Returns IdentityContext with actor='SYSTEM', ip=None,
    #   request_id=correlation_id=f'system:{job_name}:{run_id}'
```

**Source**: Blueprint §8.4 + §8.5; Architecture §7.4 IdentityContextProvider.

---

### D-13 — Configuration's typed exceptions in `configuration/errors.py`

**Decision**: Configuration defines its OWN typed exceptions, all inheriting from `CrossCuttingError` (Phase 1 base) for `FailureClassifier` integration:

```
CrossCuttingError (Phase 1)
└── ConfigurationError
    ├── ConfigError                      # boot-time validation failures
    ├── ConfigSchemaVersionMismatch
    ├── UndefinedSettingError
    ├── OutOfRangeError
    ├── WrongTypeError
    ├── WrongStorageError
    ├── ValidationError                  # Pydantic ValidationError wrapper
    ├── MissingScopeError
    ├── InvalidScopeError
    ├── ActorSanitizationError
    ├── MissingCorrelationIdError
    ├── MissingAuditContextError
    ├── SecretUnavailableError           # required + missing
    ├── SecretBackendError                # OS store inaccessible
    ├── SecretCorruptedError              # cache integrity check fails
    ├── PlaintextRequiredSecretError      # required + plaintext attempted
    ├── MigrationFailedError              # preserves pre-migration state
    └── UnknownRoleError
```

**Source**: Architecture §15.3 + Blueprint §18 + Architecture §7.1-§7.6 (per Protocol failure modes).

**Why inherit from `CrossCuttingError`**: enables Reliability `FailureClassifier` to map to `FailureCategory.CONFIGURATION_INVALID` / `SECRET_UNAVAILABLE` per Phase 1 default classifier mapping.

---

### D-14 — Sub-package layout per Blueprint §5 + §6 + §8 + §11a + §15 + §16

**Decision**: 12 sub-packages under `src/configuration/` — see `00_INDEX.md §Sub-Package Layout` for full tree.

**Source**: Blueprint §5 + §6 + §7 + §8 + §8a + §9 + §10 + §11 + §11a + §12 + §13 + §14 + §15 + §16 + §17 + §18.

---

### D-15 — RoleProfile.allowed_scopes default = `('trademarks', 'law')`

**Decision**: 3 first-impl `RoleProfile`s have `allowed_scopes=('trademarks', 'law')` (per Layer Map default).

**Source**: Blueprint §9.2 + §9.3.

---

### D-16 — DatePolicy + ReadinessGateConfig produced by ConfigProvider; consumed by BL / Communication

**Decision**: Both typed views produced by `ConfigProvider`. Phase 2 ships:
- `DatePolicy` Pydantic frozen with 5 fields per Blueprint §5.10.1 (consumed by BL Phase 5).
- `ReadinessGateConfig` Pydantic frozen with 3 fields per Blueprint §11a.2 (consumed by Communication Phase 7 readiness middleware).

**Defaults verbatim from Batch 7 reconciliation**:
- DatePolicy: `format_priority=('DD/MM/YYYY', 'DD-MM-YYYY', 'YYYY-MM-DD', 'DD MMM YYYY', 'DD MMMM YYYY', 'EXCEL_SERIAL')`, `excel_epoch_base='1899-12-30'`, `two_digit_year_cutoff=2069`, `input_prefixes=('Due:', 'NEW DEADLINE:', 'Renewal Date:')`.
- ReadinessGateConfig: `retry_after_starting_seconds=5`, `retry_after_stopping_seconds=30`, `retry_after_not_ready_seconds=30`.

**Source**: Blueprint §5.10.1 + §5.10.2 + §11a.

---

### D-17 — `ConfigProvider` is the public top-level facade; downstream layers receive typed views via injection

**Decision**: `ConfigProvider` (Pydantic-aware composition) exposes:

```python
class ConfigProvider(Protocol):
    def get_database_config(self) -> DatabaseConfig: ...
    def get_communication_config(self) -> CommunicationConfig: ...
    def get_local_machine_config(self) -> LocalMachineConfig: ...
    def get_security_config(self) -> SecurityConfig: ...
    def get_role_profile(self) -> RoleProfile: ...
    def get_startup_preference(self) -> StartupPreference: ...
    def get_settings_policy(self, role: Role) -> SettingsPolicy: ...
    def get_date_policy(self) -> DatePolicy: ...
    def get_readiness_gate_config(self) -> ReadinessGateConfig: ...
    def get_services_config(self) -> ServicesConfig: ...
    def get_secret_provider(self) -> SecretProvider: ...
    def get_identity_context_provider(self) -> IdentityContextProvider: ...
```

Lifecycle Phase 9 constructs `DefaultConfigProvider` once at boot and threads typed views into consumer layers.

**Source**: Architecture §7.1 (ConfigProvider responsibility).

---

### D-18 — Forbidden imports / patterns enforced at code level (verified at Phase 9 static checks)

**Decision**: Phase 2 follows Blueprint §21 forbidden patterns. Static check enforcement is staged:
- Phase 2: ruff per-file-ignores in `pyproject.toml` (similar pattern to Phase 1).
- Phase 9: ERROR-mode promotion for cross-cutting forbidden patterns.

**Phase 2 enforcement**:
- ✅ Forbid `from pydantic import BaseSettings` (use `from pydantic_settings import BaseSettings`) — B6 + Blueprint §4.4.
- ✅ Forbid `@validator(` Pydantic v1 patterns — B6.
- ✅ Forbid `class Config:` inside BaseModel — B6.
- ✅ Forbid plaintext fallback for required secrets (runtime check raises `PlaintextRequiredSecretError`) — Blueprint §3.6.
- ✅ Forbid module-level `_app_config` / `_secret_store` globals — Architecture Rules §7.1.
- ✅ Forbid Configuration imports of `winreg` / `from utils import messages` — Blueprint §17.
- ✅ Forbid hardcoded defaults outside Registry (manual code review for now).

**Forbidden imports inside `src/configuration/`** (Blueprint §3 + §17):
- ❌ `from PyQt6` (UI Phase 8 owns).
- ❌ `from sqlalchemy.orm import Session` (per A4 baseline + per Database boundary §3.9).
- ❌ `from fastapi` / `uvicorn` (Communication Phase 7 owns).
- ❌ `import winreg` (Lifecycle Phase 9 owns).

**Allowed imports**:
- ✅ `pydantic`, `pydantic_settings`.
- ✅ `cryptography.fernet`, `cryptography.hazmat.primitives.kdf.scrypt`, `cryptography.hazmat.primitives.hashes` (F15).
- ✅ `pywin32` (`win32crypt`, `win32api`) — Windows-only, guarded by `if sys.platform == 'win32':` (F14).
- ✅ Phase 1 `shared_primitives` Protocols + typed exceptions.
- ✅ Python stdlib (`pathlib`, `json`, `secrets`, `hashlib`, `threading`, `os`, `tempfile`, `dataclasses`, `enum`, `typing`).

---

### D-19 — Tests collocated under `tests/unit/configuration/<sub_package>/`

**Decision**: Test layout:
```
tests/unit/configuration/
├── registry/
├── models/
├── stores/
├── secrets/
├── role/
├── identity/
├── contracts/
├── migration/
├── cache/
├── firstrun/
└── provider/
```

Hypothesis property tests for:
- `IdentityContext` validation: actor sanitization fuzz, ip format validation.
- `SettingsRegistry` validation: random valid + invalid values per setting type.
- DPAPI / Fernet round-trip: encrypt → decrypt → equal.
- Atomic write durability: simulated crash mid-write → file consistent.
- Generation counter: concurrent increments stay monotonically non-decreasing.

**Source**: Blueprint §19 testing matrix.

---

### D-20 — Cryptography backend: F-004 entropy lock implemented as `threading.RLock()` around entropy file I/O

**Decision**: F-004 entropy lock invariant preservation via:

```python
class _EntropyManager:
    _LOCK = threading.RLock()
    _CACHED_ENTROPY: bytes | None = None
    _CACHED_DIGEST: bytes | None = None

    @classmethod
    def get_entropy(cls) -> bytes:
        with cls._LOCK:
            if cls._CACHED_ENTROPY is not None:
                # F-027 cache integrity check
                computed = hashlib.sha256(cls._CACHED_ENTROPY).digest()
                if computed != cls._CACHED_DIGEST:
                    raise SecretCorruptedError(...)
                return cls._CACHED_ENTROPY
            # Read or create-if-missing under single lock
            entropy = cls._read_or_create_entropy_file()
            cls._CACHED_ENTROPY = entropy
            cls._CACHED_DIGEST = hashlib.sha256(entropy).digest()
            return entropy
```

**Source**: Blueprint §7.7 + §7.8.

---

### D-21 — Secret keys hierarchical dotted notation; Registry declares `is_secret=True`

**Decision**: Secret keys follow `<domain>.<subdomain>.<key>` pattern:
- `auth.bearer_token` (server, client; required per role).
- `database.password` (server, client; always required for PostgreSQL).
- `pairing.invite_token` (server, transient; optional).
- `logging.sentry_user_salt` (all roles, optional, per CFG-SEC-01 invariant).

**Source**: Blueprint §7.1 + §7.2 + §13.1 + Architecture §13.

---

### D-22 — Plaintext dev-mode override checks: env var + frozen build + non-required

**Decision**: Plaintext dev mode permitted ONLY if ALL three conditions met:

```python
def _is_plaintext_allowed(secret_key: str, registry: SettingsDefinitionRegistry) -> bool:
    # Production check 1: env var explicitly set
    if os.environ.get('TRADEM_ALLOW_PLAINTEXT_SECRETS') != '1':
        return False
    # Production check 2: not frozen build (PyInstaller)
    if getattr(sys, 'frozen', False):
        return False
    # Production check 3: secret not declared 'is_required_for_role'
    definition = registry.lookup(secret_key)
    if definition and definition.is_required_for_role:
        return False
    return True  # dev mode + non-frozen + optional secret → allow with WARNING
```

Audit log entry recorded on every plaintext write under dev override.

**Source**: Blueprint §6.3 + §7.6.

---

### D-23 — Migration framework: forward-only + backup-before-migrate + per-version transitions

**Decision**: `Migrator` consumes ordered list of `ForwardOnlyMigration` instances. Each migration:
1. Backup current state (LocalMachineConfig file + entropy file copies).
2. Run migration (atomic per stage).
3. Verify post-migration validation against new schema.
4. On failure: restore from backup + raise `MigrationFailedError`.
5. Audit log entry.

**Migration types** (Blueprint §15.5-§15.7):
- `RenameKey(old_key, new_key, transform_fn?)`.
- `RemoveKey(key, deprecation_reason)`.
- `AddRequiredKey(key, default_value_or_prompt)`.

**Source**: Architecture §17 + Blueprint §15 (full migration blueprint).

---

### D-24 — First-run flow without late-wizard restart (MAIN-11 retired)

**Decision**: First-run state machine with these states:
1. `NOT_STARTED` (no `local_config.json` OR `first_run_completed=False`).
2. `IN_PROGRESS` (wizard running, capturing input).
3. `VALIDATING` (Configuration runs full schema validation post-wizard).
4. `PERSISTING` (atomic save: LocalMachineConfig + secrets via SecretProvider).
5. `COMPLETED` (sentinel `first_run_completed=True` set on full completion).
6. `CANCELLED` (user cancelled; no partial config persisted).
7. `FAILED` (validation or persistence failure; rollback).

Lifecycle Phase 9 invokes the state machine and continues boot in same process — NO `os.execvp` / `subprocess restart` / `_RemoteModule` sys.modules monkey-patch.

**Source**: Blueprint §14 (full first-run blueprint) + Architecture §15.5 + MAIN-11 retired per Architecture §6 row 16.

---

### D-25 — Logging integration: typed structured logging (no `print`, no raw secrets in log lines)

**Decision**: Configuration emits via Python stdlib `logging` standard library (per Phase 1 D-25). Each module uses `_LOGGER = logging.getLogger("configuration.<sub_package>")`. Phase 3 (Logging) will add a `logging.Handler` adapter that re-publishes critical warnings as events.

**Secret redaction guard** (Blueprint §7.13 + §13.11):
- `SecretValue` type wraps Pydantic `SecretStr` — `repr()` / `str()` always returns `'**********'`.
- Logger never receives raw `SecretValue.get_secret_value()` (audit-tagged for review).

**Source**: Blueprint §13.11 + §18.2 + Phase 1 D-25 (stdlib logging until Phase 3).

---

### D-26 — Configuration package depends on Phase 1 Cross-Cutting + stdlib + Pydantic + cryptography + pywin32 (Windows-only); NO PyQt6 / fastapi / sqlalchemy / sqlite3 / sentry-sdk

**Decision**: Strict import boundary enforced:

| Allowed | Forbidden |
|---------|-----------|
| `shared_primitives.*` (Phase 1 Protocols) | `PyQt6` |
| `pydantic`, `pydantic_settings` | `fastapi`, `uvicorn` |
| `cryptography.fernet`, `cryptography.hazmat.primitives.*` | `sqlalchemy`, `psycopg`, `psycopg_pool` |
| `win32crypt` (Windows-only, sys.platform-guarded) | `sqlite3` |
| Python stdlib (`pathlib`, `json`, `secrets`, `hashlib`, `threading`, `os`, `tempfile`, `dataclasses`, `enum`, `typing`, `logging`, `sys`) | `sentry_sdk` (Phase 3 owns) |
| | `winreg` (Lifecycle Phase 9 owns) |

**Source**: Blueprint §17 + Architecture Rules §2.2 (Horizontal foundations don't import from verticals).

---

### D-27 — `ConfigSchemaVersion` is integer monotonically increasing; v1 is first-impl baseline

**Decision**: `config_schema_version: int` field embedded in `LocalMachineConfig.json` top-level. First-impl version = 1 (no migrations from prior versions; rewrite-from-scratch per II-07).

**Source**: Blueprint §15.1.

**Future migrations** (Blueprint §15.5-§15.10): when schema changes, `Migrator` reads current version → applies forward-only migrations.

---

### D-28 — Per-file ruff ignores in pyproject.toml for `src/configuration/**/*.py` justified intentional patterns

**Decision**: Add per-file-ignores for Configuration:

```toml
"src/configuration/**/*.py" = [
    "RUF022",  # __all__ grouped by sub-package for readability (not alphabetic)
    "N818",    # typed errors named per Blueprint §13 / §18 (e.g., MissingAuditContextError)
    "S101",    # defensive ``assert`` invariants in primitive code paths
    "S105",    # hardcoded password strings = setting key names, not credentials
    "S311",    # ``secrets.token_bytes`` is cryptographic but ``random.Random`` for jitter not used here; reserve for future
    "C901",    # state machine classify methods inherently complex
    "S603",    # subprocess calls only inside Lifecycle/Operations code (none in Configuration)
    "S607",    # subprocess shell=True forbidden (Configuration doesn't use subprocess)
]
```

**Source**: Phase 1 D-26 precedent + Configuration Blueprint §21.

---

### D-29 — Hypothesis property tests for typed-config validators

**Decision**: Hypothesis strategies for:
- `IdentityContext.actor` sanitization (random non-empty Unicode strings → expected sanitized form).
- `Setting.validators` round-trip (random valid value within range → accepted; random invalid value → rejected).
- DPAPI/Fernet encrypt-decrypt: random `secrets.token_bytes(N)` → encrypt → decrypt → equal.
- Generation counter: concurrent N-thread increments → final value equals N (no missed increments).

**Source**: Blueprint §19 testing matrix + Phase 1 D-29 precedent + baseline I21.

---

### D-30 — Documentation note: NO test for production DPAPI calls (Windows-only); use Fernet for cross-platform CI tests

**Decision**: `tests/unit/configuration/secrets/test_dpapi_backend.py` skipped on non-Windows via `@pytest.mark.skipif(sys.platform != 'win32', ...)`. CI tests use Fernet backend exclusively. DPAPI integration test runs only on Windows CI runners (Phase 0 ci.yml is multi-platform).

**Source**: Blueprint §19 test infrastructure prerequisites + F14 baseline (Windows-only).

---

## Decisions NOT Made (Open Questions Deferred)

Per Blueprint §23:

| Open Question | Reason for deferral |
|---------------|---------------------|
| §23.1 Cross-process Eventing dependency | Cross-process invalidation is BLOCKED until Communication SSE bridging in Phase 7 |
| §23.2 Pydantic v2 specific version pin | First-impl uses `>=2.9, <3.0` per B6 baseline |
| §23.3 Cross-platform OS credential backend | Windows-only initial; Fernet works elsewhere |
| §23.5 Enterprise vault integration | Out of scope |
| §23.6 Migration tooling specifics | First-impl: custom `ForwardOnlyMigration` runner, no Alembic-style external library |
| §23.7 Audit retention period | Default = same as Database audit retention (Phase 4) |
| §23.8 Per-user multi-user-per-machine | First-impl: single-user-per-machine |
| §23.9 Dev-mode plaintext override specifics | First-impl: `TRADEM_ALLOW_PLAINTEXT_SECRETS=1` env var per D-22 |
| §23.10 Static enforcement tooling | First-impl: ruff per-file-ignores + manual code review (Phase 9 ERROR-mode promotion) |

---

> **التاريخ**: 2026-05-07.
> **القاعِدَة**: لا قَرار بدون evidence. لا evidence بدون file:line citation.
