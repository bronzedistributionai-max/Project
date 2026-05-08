# 01 — Configuration & Identity Implementation Blueprint

> **هذا الملف = bridge بين architecture المُعتَمَدَة (`00_configuration_identity_future_architecture.md`) و coding patches لاحِقَة.**
> لا code هنا. لا config files. لا migration scripts. لا secrets scripts. هذه آخر مَرحَلَة قَبل البَدء بالكِتابَة.

---

## 1. Purpose

`00_configuration_identity_future_architecture.md` اعتُمِدَ مع 9 architecture decisions:
1. Typed config model.
2. Single SettingsDefinitionRegistry.
3. Strict local/shared/secret boundary.
4. OS credential store + encrypted fallback + plaintext PROHIBITED for required.
5. Explicit IdentityContext.
6. ContextVars limited to Communication boundary.
7. Declarative RoleProfile.
8. DatabaseConfig injection.
9. Schema versioning + migration.

هذا الملف يُحَوِّل تلك architecture إلى **implementation decisions** يَتَّبِعها coding worker لاحِقاً. كل decision له:
- المُشكِلَة في current التي تَحُلّها.
- الـ guarantee في future التي تَحفَظها.
- الـ anti-pattern التي تَتَجَنَّبها.
- الـ risk التي تُدخِلها.
- الـ acceptance test الذي يُثبِت أنها تَعمَل.

**لا يُكتَب هنا**:
- Python code.
- typed model class definitions.
- config schemas as code.
- secrets migration scripts.
- settings UI implementation.

**يَلتَزِم بـ**:
- `00_configuration_identity_future_architecture.md` (architecture baseline).
- `00_FUTURE_OWNERSHIP_MANIFEST.md` (single-owner rule + Manifest §4 ownership decisions).
- `00_FUTURE_ARCHITECTURE_RULES.md` (5 إِلزامية + dependency direction).
- `02_database/future/00_database_future_architecture.md` (DatabaseConfig injection).
- `02_database/future/01_database_implementation_blueprint.md` (SettingsStorageRepository + audit context).

---

## 2. Approved Architecture Inputs

من `00_configuration_identity_future_architecture.md`:

| Decision | المُعتَمَد | المَرجِع |
|----------|-----------|---------|
| **Typed config model** | Typed objects (framework deferred to هذا الـ blueprint) | architecture §6.1 |
| **Settings registry** | Single `SettingsDefinitionRegistry` كـ source of truth | architecture §5 entry 4 + §6.1 + §7.2 |
| **Local/shared/secret split** | Strict boundary via Registry-declared ownership | architecture §6.2 + §12 |
| **Secrets storage** | OS credential store + encrypted fallback + plaintext PROHIBITED for required | architecture §6.3 + §13 |
| **Plaintext policy** | لا plaintext fallback for required secrets | architecture §6.3 + §13.5 |
| **IdentityContext** | Explicit immutable context object passed through contracts | architecture §6.4 + §14 |
| **ContextVar boundary** | ContextVars limited to Communication middleware | architecture §6.4 + §14.10 |
| **RoleProfile** | Declarative Registry، first-class server/client/standalone | architecture §6.5 + §9 |
| **DatabaseConfig injection** | Configuration produces، Lifecycle injects، Database consumes | architecture §8 |
| **Schema versioning** | `config_schema_version` + forward-only + backup-before-migrate | architecture §15 + §17 |
| **Fail-closed** | Invalid config / missing required secret → boot abort | architecture §15.2 + §20.1 |
| **Cache invalidation** | Sync local primary + Eventing secondary (cross-process) | architecture §16 |

**Open questions affecting implementation** (architecture §21):
- Cross-platform OS credential backend (Windows initial).
- Typed config framework (deferred to this blueprint — §4).
- Cross-process event propagation (Eventing primitive design — §16).
- Migration tooling (deferred to this blueprint — §15).

---

## 3. Implementation Principles

كل code patch في Configuration & Identity layer لاحِقاً يَلتَزِم بهذه:

### 3.1 No raw dict access outside Configuration internals
- لا `config.get('key', default)` في consumers.
- consumers يَستَهلِكون typed objects (`DatabaseConfig`, `CommunicationConfig`, etc.).
- raw dict access مَحصور داخل Configuration loader ↔ storage adapter.

### 3.2 No duplicated defaults
- Default value declared **مَرَّة واحدة** في `SettingsDefinitionRegistry`.
- لا `DEFAULT_X = ...` constants خارج Registry.
- لا DB CHECK constraints مَكتوبة يَدوياً مع value duplicated.

### 3.3 No duplicated validation ranges
- Range / format / type declared في Registry فقط.
- UI form validation reads from Registry metadata.
- DB CHECK constraints generated from Registry definitions.

### 3.4 No direct config file writes outside Configuration
- لا `open('app_config.json', 'w')` في UI / Services / Database.
- All writes through Configuration write API.
- atomic-write pattern (tmp + os.replace) preserved internally.

### 3.5 No direct secret access outside SecretProvider
- لا `from utils import secret_store` في UI / Services / Database / Communication.
- All secret access via injected SecretProvider.
- Even Configuration loader uses SecretProvider abstraction، not direct backend calls.

### 3.6 No plaintext fallback for required secrets
- `is_required=True` → fail-closed لو OS store + encrypted fallback unavailable.
- لا silent downgrade to plaintext.
- لا "WARNING + continue" path for required.

### 3.7 No hidden global active scope
- `_active_scope` global eliminated.
- Active scope = persistent setting via Storage Repository.
- Per-request scope = IdentityContext field.

### 3.8 No ContextVar reads outside boundary adapters
- ContextVars allowed only في Communication middleware code.
- Repositories / Application Services / Business Logic / UI receive `IdentityContext` as explicit parameter.
- لا `current_user.get()` خارج Communication.

### 3.9 No Database importing Configuration modules
- Static check: لا `from utils import app_config` في Database modules.
- Static check: لا `from utils import secret_store` في Database modules.
- Database receives `DatabaseConfig` via Lifecycle injection only.

### 3.10 No UI writing settings directly
- UI submits via Configuration write API (returns typed errors).
- لا `local_settings.set()` in UI handlers.
- لا `app_config.update()` in UI handlers.

### 3.11 No Services reading raw config files
- Services receive `ServicesConfig` (or specific feature config) via injection.
- لا `open('app_config.json', 'r')` in scheduler/notifier/import.

### 3.12 Every config write validated before persistence
- Registry-driven validation runs before storage write.
- Out-of-range / wrong type / unknown key → typed exception، write rejected.

### 3.13 Every config write atomic
- atomic write pattern: tmp + fsync + os.replace.
- under single lock per storage backend.
- F-29 invariant preserved.

### 3.14 Every setting has owner and storage classification
- Registry entry includes `ownership: 'local' | 'shared' | 'secret'`.
- write API routes by ownership.
- cross-store write rejected at API boundary.

### 3.15 Every secret is masked in logs / UI
- `SecretValue` type: `repr() → '•••'`، `str() → '•••'`.
- Logger redaction integrated (Logging owns redaction policy per Manifest §4.1).
- UI display shows masked or "Set" / "Unset" boolean.

### 3.16 Every config migration backs up first
- migration runner: backup → migrate → verify → on-failure restore.
- backup verification before migration starts.
- failure → restore + boot abort loud.

### 3.17 Every invariant has a test
- لا comment-only enforcement (Architecture Rules §7.2).
- F-NNN markers in current/ documentation only.
- Future markers (per Manifest §8) for documentation; tests + types for protection.

---

## 4. Recommended Typed Config Stack

### 4.1 Decision

**Pydantic v2 typed models for config objects + Pydantic Settings for environment-aware loading + custom Registry layer.**

**ليس**: ad-hoc dict validation. ليس dataclasses + manual validation. ليس attrs. ليس env-var-only.

### 4.2 Why this fits (مَربوط بـ evidence)

#### Eliminates raw dict drift
- Current code: `app_config.get('token', '')` → returns whatever type happens to be في JSON. type drift على schema change = silent bug.
- Pydantic v2 enforces types at construction: invalid type raises `ValidationError` immediately.
- All consumers receive typed objects (`DatabaseConfig`, `ServerProfile`، etc.) — لا `cfg.get(...)` chains.

#### Keeps defaults / ranges في one place
- Pydantic field definitions support `default=`, `ge=`, `le=`, `min_length=`, `max_length=`, `pattern=`، custom `field_validator`.
- Registry exposes these as metadata for UI + DB CHECK generation.
- `field_validator` decorators run on construction — single source of truth.

#### Validates at load + write
- `BaseModel.model_validate(...)` → load-time validation.
- Custom write API: `Registry.set(key, value)` → pre-write validation against schema.
- Post-write: model reconstructed from storage → validates round-trip.

#### Produces typed objects for other layers
- `DatabaseConfig(BaseModel)`: `host: str، port: int، password: SecretStr، pool_size: int = 10`.
- `CommunicationConfig`، `ServerProfile`، `ClientProfile`، `LocalMachineConfig`، `SecurityConfig` — كُلّها BaseModel subclasses.
- Type-checked at every consumer boundary.

#### Validates schema versioning
- Pydantic v2 supports schema generation (JSON Schema export).
- `config_schema_version` field embedded in model.
- migration runner reads version → applies transformations.

#### `SecretStr` native support
- Pydantic v2 ships `SecretStr` / `SecretBytes` types: `repr() = '**********'`، prevents accidental logging.
- Maps directly to §3.15 secret masking principle.

### 4.3 Risks introduced

1. **Pydantic v2 dependency size**: pydantic-core (Rust binary) adds ~3MB to install. **mitigation**: acceptable for desktop app deployment.
2. **Pydantic v2 breaking from v1**: v1 → v2 migration was significant. Coding worker must use v2 API exclusively. **mitigation**: pin to `pydantic>=2.0,<3.0` in dependencies + coding rules forbid v1 patterns.
3. **Validator complexity**: custom `field_validator` / `model_validator` can hide logic. **mitigation**: validation rules declared declaratively where possible; complex rules tested in isolation.
4. **Performance overhead**: model construction validates every field. For high-frequency reads، use cached typed object، not re-construct per call. **mitigation**: Configuration loader builds typed objects once at boot، caches.

### 4.4 Coding rules controlling this stack

1. **All config models inherit from `BaseModel`** (`BaseSettings` for env-aware).
2. **`SecretStr` for all secret fields** — never `str` for tokens / passwords.
3. **`Field(...)` for defaults + constraints** — declarative.
4. **`model_config = ConfigDict(frozen=True)`** for immutable models (DatabaseConfig، IdentityContext).
5. **`field_validator` for custom validation** — declared per-field.
6. **`model_validator(mode='after')` for cross-field validation** (e.g., role-specific required fields).
7. **No Pydantic v1 patterns** — لا `class Config:` (use `model_config`)، لا `validator()` decorator (use `field_validator`).
8. **No raw `.dict()` calls** — use `model_dump()` (v2 API).
9. **Schema version field on every top-level config model**.

### 4.5 What this rejects

- ❌ Raw dict + custom validation: reinvents Pydantic at higher cost.
- ❌ dataclasses + manual validation: validation logic scattered, no built-in error types.
- ❌ attrs: middle-ground without strong validation ecosystem.
- ❌ env-var-only: Layer Map declares 3 modes with file-backed config; env-var-only doesn't fit.
- ❌ Pydantic v1: deprecated، migration cost would repeat.

### 4.6 Acceptance tests

- [ ] Static check: لا `from pydantic.v1 import` (CI grep).
- [ ] Static check: لا `class Config:` inside BaseModel subclasses (v1 pattern).
- [ ] Type test: `DatabaseConfig.password` type = `SecretStr`، not `str`.
- [ ] Validation test: out-of-range value raises `ValidationError`.
- [ ] Schema generation test: `model_json_schema()` produces consistent JSON Schema.
- [ ] Frozen test: attempting to mutate frozen model raises.

---

## 5. SettingsDefinitionRegistry Blueprint

### 5.1 Conceptual SettingDefinition

> **Conceptual record، ليس code. structure description.**

```
SettingDefinition:
  key: str                              # canonical key (e.g., 'database.pool_size')
  type: Type                             # int | str | bool | float | SecretStr | enum
  default: Any                           # default value (or None for required-no-default)
  ownership: 'local' | 'shared' | 'secret'
  storage: StorageBackend                # routed automatically by ownership
  range: ValidationRule | None           # ge/le for numeric، pattern for str، enum for choices
  format: str | None                     # e.g., 'url'، 'fingerprint'، 'path'
  requires_restart: bool                 # apply on restart vs immediate
  is_secret: bool                        # masking policy
  ui_visibility: 'hidden' | 'readonly' | 'editable'
  audit_policy: 'audit' | 'audit_masked' | 'no_audit'
  schema_version_introduced: int          # for migration
  schema_version_deprecated: int | None   # for renames/removal
  required_for_roles: list[Role] | None  # if required only for specific roles
  description: str                        # human-readable for docs / UI tooltip
  validators: list[Callable] | None      # custom validators (run on write)
```

### 5.2 Registry organization

- **Single immutable Registry** loaded at boot from declarative source.
- Source = Python module (declarative، type-checked).
- Future: may load from YAML/JSON if dynamic schema needed (open question).
- Registry exposes:
  - `lookup(key) -> SettingDefinition | None`.
  - `all_settings() -> list[SettingDefinition]`.
  - `settings_for_role(role) -> list[SettingDefinition]`.
  - `validate_value(key, value) -> Result | ValidationError`.
  - `defaults() -> dict[str, Any]`.

### 5.3 How new settings added

1. Add SettingDefinition entry to declarative source.
2. Bump `schema_version_introduced` if breaking.
3. If shared storage: migration runner detects new key, inserts default in DB.
4. If local storage: next write picks up new key with default.
5. UI auto-renders from Registry (لا UI form change unless display tweaks).

### 5.4 How removed settings handled

1. Mark `schema_version_deprecated = N` in Registry.
2. Migration runner removes key from storage on schema version bump.
3. Code consumers fail-loud if reference deprecated key (log + ValidationError).
4. Removed entries stay in Registry for at least one version (graceful deprecation).

### 5.5 How renamed settings migrated

1. Add new entry with new key + `schema_version_introduced = N+1`.
2. Mark old entry `schema_version_deprecated = N+1` + `migrated_to: <new_key>`.
3. Migration runner copies old value to new key on schema bump.
4. Audit log records rename.

### 5.6 How DB storage validates keys against Registry

- `SettingsStorageRepository.set(key, value)`:
  1. lookup `SettingDefinition` from Registry.
  2. لو key not in Registry → raise `UndefinedSettingError`.
  3. لو ownership != 'shared' → raise `WrongStorageError`.
  4. Validate value against definition.
  5. Write to DB if valid.

### 5.7 How UI renders settings without owning meaning

- UI receives `SettingsPolicy` = filtered Registry entries by `ui_visibility = 'editable'`.
- UI generates form fields based on `type` + `range` + `format`.
- UI does NOT hardcode defaults أو ranges.
- لو Registry changes، UI auto-adapts (Registry is single source).

### 5.8 How default duplication prevented

- Static check: لا `default=` in `SettingsStorageRepository` writes.
- Static check: لا `DEFAULT_X = ...` constants outside Registry.
- DB CHECK constraints generated from Registry on migration.
- UI defaults read from Registry at render time.

### 5.9 Acceptance tests

- [ ] Static check: لا hardcoded defaults outside Registry source.
- [ ] Storage test: write to non-existent key raises `UndefinedSettingError`.
- [ ] Storage test: write with wrong ownership raises `WrongStorageError`.
- [ ] Migration test: rename setting copies value to new key.
- [ ] UI test: form fields match Registry definitions.

### 5.10 Required first-implementation Registry entries (Batch 7 — canonical)

The following SettingDefinition entries MUST be present in the Registry on first implementation. Each row is a `SettingDefinition` per §5.1; values not listed are inferred from defaults (e.g., `validators = []`, `description` per setting).

#### 5.10.1 DatePolicy entries (Batch 7 / Batch 6 follow-up — RCG-004 / F-018 closure)

These produce the `DatePolicy` typed view consumed by Business Logic per BL Architecture §6.3 + BL Blueprint §13.1 + §8.4 + §8.4a.

```
SettingDefinition:
  key: 'date.format_priority'
  type: tuple[str, ...]
  default: ('DD/MM/YYYY', 'DD-MM-YYYY', 'YYYY-MM-DD', 'DD MMM YYYY', 'DD MMMM YYYY', 'EXCEL_SERIAL')
  ownership: 'shared'
  storage: SharedSettingsStore
  range: None  # tuple of known format identifiers; validators reject unknown identifiers
  validators: [is_known_format_identifier]
  requires_restart: False
  is_secret: False
  ui_visibility: 'editable'
  audit_policy: 'audit'
  description: 'Ordered date-format priority for DD/MM-vs-MM/DD disambiguation. Per BL §8.5.'

SettingDefinition:
  key: 'date.excel_epoch_base'
  type: str  # ISO-8601 date string; loader parses to date object inside DatePolicy
  default: '1899-12-30'  # canonical per BL Blueprint §8.8 / RCG-005 / F-019
  ownership: 'shared'
  range: enum: ['1899-12-30']  # only the canonical Excel 1900-date-system base; documented for schema discipline
  validators: [is_canonical_excel_epoch]
  requires_restart: False
  is_secret: False
  ui_visibility: 'readonly'  # operator may NOT change without future Architecture amendment
  audit_policy: 'audit'
  description: 'Canonical Excel serial epoch base. Editing forbidden in first implementation; future amendment requires explicit Database + BL approval.'

SettingDefinition:
  key: 'date.locale_months'
  type: tuple[MonthLocale, ...]
  default: <MonthLocale tuple covering English + Arabic month names per BL Blueprint §8.7>
  ownership: 'shared'
  range: None
  validators: [is_well_formed_month_locale_tuple]
  requires_restart: False
  is_secret: False
  ui_visibility: 'editable'  # adding a language = Configuration data change, not parser code change
  audit_policy: 'audit'
  description: 'Locale-aware month name tuples consumed by BL date parser. Add a language by extending the tuple.'

SettingDefinition:
  key: 'date.two_digit_year_cutoff'
  type: int
  default: 2069  # canonical per BL §8.9
  ownership: 'shared'
  range: ge:1970, le:2099
  requires_restart: False
  is_secret: False
  ui_visibility: 'editable'
  audit_policy: 'audit'
  description: 'Two-digit year interpretation cutoff. 00..N → 20xx; (N+1)..99 → 19xx.'

# === Canonical key for Batch 6 / RCG-004 / F-018 follow-up ===
SettingDefinition:
  key: 'date.input_prefixes'
  type: tuple[str, ...]
  default: ('Due:', 'NEW DEADLINE:', 'Renewal Date:')   # canonical per BL Blueprint §8.4a
  ownership: 'shared'
  storage: SharedSettingsStore
  range: None  # tuple of non-empty strings
  validators: [
    is_tuple_of_non_empty_strings,            # reject empty strings + non-string entries
    rejects_secrets_and_credentials,          # disallow values that look like tokens/passwords
    rejects_raw_regex_metacharacters,         # raw regex syntax is FORBIDDEN unless explicitly approved
                                              # (the BL parser strips literals; not regex patterns)
  ]
  requires_restart: False
  is_secret: False
  ui_visibility: 'editable'   # operator may add Arabic / locale prefixes via Configuration data
  audit_policy: 'audit'
  description: 'Accepted incoming-deadline-text prefixes stripped before format parsing. Case-insensitive matching is BL parser behavior; configured values are data only. Trailing colon IS part of the prefix string. Arabic equivalents added by extending the tuple — does NOT require parser code change. UI display labels (e.g., "Deadline", "Due date") are owned by UI / i18n catalog (Manifest §4.7) and are independent of this setting.'
```

Forbidden under future for `date.input_prefixes`:
- ❌ Hardcoded prefix lists in BL parser code outside policy defaults / tests (per BL Blueprint §8.4a + §13.1).
- ❌ Regex patterns or wildcard prefixes (the parser strips literal prefixes only; future regex-prefix support requires explicit Architecture amendment).
- ❌ Configuration mirroring UI display labels into this setting (UI labels remain UI / i18n catalog).
- ❌ Multiple competing prefix-list keys (e.g., `parser.date_prefixes` AND `date.input_prefixes`) — the canonical key is `date.input_prefixes` only.

#### 5.10.2 ReadinessGateConfig entries (Batch 7 / Batch 3 follow-up — Lifecycle ↔ Communication readiness)

These produce the `ReadinessGateConfig` typed view consumed by Communication readiness middleware per Communication Blueprint §24a.3 + Lifecycle Blueprint §10.8. Defaults align with Batch 3 reconciliation and Communication Architecture §23.11.

```
SettingDefinition:
  key: 'readiness.retry_after_starting_seconds'
  type: int
  default: 5    # canonical per Communication Blueprint §24a.3 + Lifecycle Blueprint §10.8 (Batch 3)
  ownership: 'shared'
  storage: SharedSettingsStore
  range: ge:1, le:300   # zero is FORBIDDEN — defeats gate; max bounded to avoid pathological retry storms
  validators: [is_positive_int_bounded]
  requires_restart: False
  is_secret: False
  ui_visibility: 'editable'
  audit_policy: 'audit'
  description: 'Retry-After header value (seconds) for 503 SERVER_STARTING responses during startup phase progression.'

SettingDefinition:
  key: 'readiness.retry_after_stopping_seconds'
  type: int
  default: 30   # canonical per Communication Blueprint §24a.3 + Lifecycle Blueprint §10.8 (Batch 3)
  ownership: 'shared'
  range: ge:1, le:600
  validators: [is_positive_int_bounded]
  requires_restart: False
  is_secret: False
  ui_visibility: 'editable'
  audit_policy: 'audit'
  description: 'Retry-After header value (seconds) for 503 SERVER_STOPPING responses during shutdown phase. Higher than starting since shutdown is terminal for this process.'

SettingDefinition:
  key: 'readiness.retry_after_not_ready_seconds'
  type: int
  default: 30   # canonical per Communication Blueprint §24a.3 + Lifecycle Blueprint §10.8 (Batch 3)
  ownership: 'shared'
  range: ge:1, le:600
  validators: [is_positive_int_bounded]
  requires_restart: False
  is_secret: False
  ui_visibility: 'editable'
  audit_policy: 'audit'
  description: 'Retry-After header value (seconds) for 503 SERVER_NOT_READY responses (init_error / unrecoverable initialization failure — R6-13 / F-044 preserved).'
```

Forbidden under future for `ReadinessGateConfig`:
- ❌ Configuration declaring or owning **readiness state** (state is Lifecycle-owned per Lifecycle Architecture §21 + Communication Architecture §23.11).
- ❌ Configuration declaring or owning **route enforcement** (route classification + 503 envelope is Communication-owned per Communication Blueprint §24a).
- ❌ Communication holding hardcoded magic Retry-After constants (5 / 30 / 30) in middleware code once `ReadinessGateConfig` is wired — middleware must consume the typed view (per Communication Blueprint §24a.3).
- ❌ Lifecycle holding a separate / parallel set of retry-after values — single source of truth is `ReadinessGateConfig` here.
- ❌ Multiple incompatible config-key namespaces (e.g., `lifecycle.retry_after_*` AND `communication.retry_after_*`) — the canonical namespace is `readiness.*` only.
- ❌ Zero values (zero would mean "retry immediately" which defeats the gate's purpose).

#### 5.10.3 IdentityContext / AuditContext typed dataclasses (Batch 7 / Batch 2 follow-up)

These are NOT SettingDefinition entries (identity is per-request, not configuration). They are typed dataclasses owned by Configuration & Identity per Architecture §6.4 + §7.4. The Blueprint declares their canonical shape in §8 (IdentityContext) + §8a (AuditContext — added below).

---

## 6. Config Storage Blueprint

### 6.1 LocalMachineConfig Store

#### Storage format
- **JSON file** initially. Wrapped behind `LocalConfigStorage` typed contract.
- File path: `%LOCALAPPDATA%\TrademarkMonitor\local_config.json` (Windows-relative، current pattern preserved).
- File format may evolve (TOML / YAML) — wrapper insulates consumers.

#### Atomic write strategy
- Write to `local_config.json.tmp` → fsync → `os.replace()`.
- Single `RLock` per file.
- `CFG-LS-01` atomic-write invariant preserved (renamed from legacy `F-008` per Batch 13 / F-026 marker namespace cleanup; current code reference: `utils/local_settings.py:F-008` atomic `set()` lock — concurrent set() calls serialized via `_lock` wrapping read-modify-write).

#### Backup strategy
- Pre-migration: copy current file to `local_config.json.backup-v{N}`.
- On corruption detected at load: attempt restore from latest backup.
- Manual recovery path: operator overwrites via setup tool.

#### Schema version
- `config_schema_version` field embedded in JSON top-level.
- Migration runner detects mismatch on load.

#### Corruption recovery
- Detect: JSON parse error OR schema validation failure.
- Step 1: log loud + attempt backup restore.
- Step 2: لو no backup OR backup corrupt: prompt user via UI for re-setup OR use defaults for non-required.
- Step 3: لو required fields missing post-recovery: boot aborts loud.

#### Fields ALLOWED here (per Registry ownership='local')
- `theme`, `start_on_boot`, `notifications_enabled_on_this_pc`.
- `role` (current machine role).
- `client.server_url`, `client.fingerprint` (client mode).
- `server.bind_host`, `server.bind_port` (server mode).
- `database.host`, `database.port`, `database.database`, `database.user` (NOT password).
- `last_active_scope` (UI singleton convenience — actual scope sourced via Configuration).
- `window_geometry` (per-window UI state).

#### Fields FORBIDDEN here
- ❌ Secrets (token، DB password) — go to SecretProvider.
- ❌ Shared settings (notification thresholds، backup retention) — go to Database storage.
- ❌ Per-scope state (active scope per workspace) — depends on role; standalone may keep local، server keeps in Database.

#### Acceptance tests
- [ ] Atomic write test: simulated crash mid-write → file stays valid.
- [ ] Corruption recovery test: corrupt JSON → backup restored.
- [ ] Boundary test: writing 'shared' key to LocalConfigStorage raises.
- [ ] Schema migration test: old version loaded → migrated atomically.

### 6.2 Shared Settings Store

#### Database-backed via SettingsStorageRepository
- Per `02_database/future` §7.4 + §12.5 — Database owns storage adapter.
- `app_settings` table with `(key, value, generation, updated_at)` columns.
- Configuration consumes Repository contract (لا direct table access).

#### Generation counter
- Atomic `UPDATE app_settings SET value = ?, generation = generation + 1 WHERE key = ? RETURNING generation`.
- Caller stores generation snapshot for stale-detection.

#### Synchronous post-write hooks
- Storage Repository fires hook synchronously after commit (per `02_database/future` §7.4).
- Configuration cache subscribers receive notification.
- Hook execution under same connection as write (commit boundary).

#### DB storage validates registry keys
- `SettingsStorageRepository.set(key, value)`:
  1. Configuration provides Registry-aware wrapper.
  2. Wrapper validates key + ownership + value before passing to Storage.
  3. Storage simply writes — validation owned by wrapper.

#### Shared / per-scope policy
- Settings sharing same key across all workspaces: stored as scope-agnostic row.
- Per-workspace settings (e.g., scope-specific notification policy): key includes scope namespace (`workspace.{scope}.{setting}`).
- Registry declares per-scope keys explicitly.

#### Acceptance tests
- [ ] Generation increments atomically.
- [ ] Write to local-only key via shared API raises.
- [ ] Post-write hook fires synchronously.
- [ ] Scope-specific keys do NOT leak across workspaces.

### 6.3 Secret Store

#### SecretProvider owns secret persistence
- Single contract abstracts backend selection.
- Backend implementations:
  - **Backend 1 (primary, Windows)**: pywin32 DPAPI (current pattern preserved as one backend).
  - **Backend 2 (fallback)**: encrypted file (Fernet + per-install entropy + scrypt KDF).
  - **Backend 3 (cross-platform future)**: `keyring` library wrapping OS credential store (deferred — open question §23).

#### Plaintext PROHIBITED
- لا "Tier 3 plaintext" in production.
- Dev mode override (NOT production):
  - explicit `TRADEM_ALLOW_PLAINTEXT_SECRETS=1` env var.
  - boots with WARNING + audit log entry.
  - never enabled in frozen builds (CI grep + runtime check).
- Required secrets always enforce backend availability.

#### Backend selection
- At boot: SecretProvider probes backends in priority order.
- Selected backend cached for process lifetime.
- لو no backend available + required secrets exist: boot aborts loud.

#### Required vs optional secrets
- Registry declares `is_secret` + `is_required_for_roles`.
- Required secrets: fail-closed if backend unavailable.
- Optional secrets: degraded-mode acceptable (logged loud).

#### Acceptance tests
- [ ] Plaintext write of required secret rejected (CI runtime check).
- [ ] لا backend available + required secret → boot abort.
- [ ] OS store unavailable + Fernet available + required secret → fallback OK.
- [ ] Backend selection probed once at boot، cached.

### 6.4 Storage Router

#### Routing logic
```
ConfigWriteAPI.set(key, value):
  definition = Registry.lookup(key)
  if not definition:
    raise UndefinedSettingError(key)
  
  validate(value) against definition.range/type/validators
  if invalid:
    raise ValidationError
  
  match definition.ownership:
    case 'local': LocalConfigStorage.set(key, value)
    case 'shared': SettingsStorageRepository.set(key, value)
    case 'secret': SecretProvider.set(key, value)
  
  publish_change_event(key, definition)
```

#### Failure if caller tries wrong storage
- لا direct LocalConfigStorage / SettingsStorageRepository / SecretProvider exposure to consumers.
- All writes via `ConfigWriteAPI` (Configuration-internal).
- Consumers receive typed config objects (read-only).
- Updates submitted via `ConfigWriteAPI.set` from authorized layers (UI، Lifecycle).

#### Acceptance tests
- [ ] Static check: لا direct storage backend imports outside Configuration internal modules.
- [ ] Routing test: 'local' key routes to LocalConfigStorage.
- [ ] Routing test: 'shared' key routes to SettingsStorageRepository.
- [ ] Routing test: 'secret' key routes to SecretProvider.
- [ ] Boundary test: cross-store attempt rejected at API.

---

## 7. SecretProvider Blueprint

### 7.1 Secret key naming

- Hierarchical dotted notation: `<domain>.<subdomain>.<key>`.
- Examples:
  - `auth.bearer_token`
  - `database.password`
  - `pairing.invite_token`
  - `logging.sentry_user_salt`
- Registry declares all keys with `is_secret=True`.

### 7.2 Required vs optional classification

| Secret | Required for | Optional for |
|--------|--------------|--------------|
| `auth.bearer_token` | server، client | standalone |
| `database.password` | server، client | standalone (if local SQLite-style fallback) — but per Database/future = PostgreSQL، so always required |
| `pairing.invite_token` | server (transient) | client، standalone |
| `logging.sentry_user_salt` | none (always optional، per Manifest §4.4) | all roles |

### 7.3 Backend priority

1. **OS credential store** (DPAPI initial، keyring future for cross-platform).
2. **Encrypted file** (Fernet + per-install entropy + scrypt) — Tier 2 from current.
3. **PROHIBITED: plaintext** — dev mode only with explicit flag، never frozen build.

### 7.4 OS credential store backend

- Initial implementation: pywin32 DPAPI (current secret_store Tier 1 pattern preserved as backend).
- Per-install entropy file (32-byte، F-27 invariant preserved).
- Cache integrity check via SHA-256 (F-027 invariant preserved).
- F-004 entropy lock invariant preserved (CRITICAL — DO NOT loosen).
- Self-describing prefix: `dpapi:` (for backend identification).

### 7.5 Encrypted fallback backend

- Fernet (AES-128-CBC + HMAC-SHA256) — current Tier 2 pattern preserved.
- scrypt KDF: N=2^14، r=8، p=1، dklen=32 — current values preserved.
- Self-describing prefix: `fernet:`.
- Per-install entropy used as scrypt salt.

### 7.6 Plaintext prohibition

- Static check: لا `'plaintext'` mode reachable in production code paths.
- Runtime check: `is_required_for_role(current_role)` + plaintext attempted → raise `PlaintextRequiredSecretError`.
- Dev mode override: `TRADEM_ALLOW_PLAINTEXT_SECRETS=1` + non-frozen + non-required → permitted with WARNING + audit.
- Frozen build: env var ignored + plaintext always rejected (mirrors current SHOW-SPY frozen check).

### 7.7 Per-install entropy handling

- 32-byte file: `%LOCALAPPDATA%\TrademarkMonitor\.secret_entropy.bin`.
- Generated on first secret write (F-27 preserved).
- Permissions: user-only ACL (Windows DACL).
- F-004 entropy lock invariant: read + create-if-missing under single lock.

### 7.8 Cache integrity

- SHA-256 hash of cached entropy verified on every secret access (F-027 preserved).
- Mismatch → `SecretCorruptedError` + boot abort.

### 7.9 Legacy secret migration

- Pre-F-27 envelopes (no per-install entropy) supported via legacy decrypt path (current pattern preserved).
- Forward migration: على save، re-encrypt with current entropy.
- Deprecation: legacy compat retained for 1+ schema version cycles (open question §23).

### 7.10 Token rotation

- `SecretProvider.rotate(key) -> new_value`:
  1. Generate new value (caller-supplied OR cryptographic random).
  2. Store new value via SecretProvider backend.
  3. Atomic transition: old key invalidated، new key stored.
  4. Publish rotation event.
- F-14 invariant preserved (Communication clears cache on event).
- Old token rejected in subsequent verification.

### 7.11 DB password handling

- Stored in SecretProvider with key `database.password`.
- `DatabaseConfig` constructor resolves password via `SecretProvider.get('database.password')`.
- Pydantic `SecretStr` type wraps resolved value.
- Database connection string masked in logs.
- Rotation: rotate via SecretProvider + restart Database connection pool.

### 7.12 Pairing token handling

- Generated by Communication (Security primitive).
- Stored via SecretProvider with TTL (transient).
- Cleaned up after successful pairing OR expiry.

### 7.13 Secret masking

- `SecretValue` type = Pydantic `SecretStr`.
- `repr() / str() → '**********'`.
- Direct value access only via `.get_secret_value()` (audit-tagged for review).

### 7.14 Logging redaction expectations

- Logging owns redaction policy (per Manifest §4.1).
- Configuration provides masked types — Logging integration scrubs known secret keys.
- لا secret value reaches log records (CI grep test verifies).

### 7.15 UI display expectations

- UI displays "Set" / "Unset" boolean for secret presence.
- "Reveal" action (rate-limited، audited) for explicit display.
- Rotation UI shows "Rotated successfully" without revealing value.

### 7.16 Machine transfer behavior

- New machine = new entropy file = old encrypted secrets unreadable (security feature).
- Operator must re-supply secrets via setup tool.
- لا automated cross-machine secret transfer.

### 7.17 Recovery if secret missing / corrupt

- Required missing: boot abort + setup tool prompt.
- Required corrupt: cache integrity check fails → boot abort + manual rotation guide.
- Optional missing: degraded mode (logged loud).

### 7.18 Acceptance tests

- [ ] Plaintext write of required secret in frozen build → reject.
- [ ] Plaintext write in dev mode without env var → reject.
- [ ] Rotation: old token rejected in next verification.
- [ ] Cache integrity mismatch → SecretCorruptedError.
- [ ] CI grep: لا `secret_value` in log output samples.
- [ ] Backend probe: OS store unavailable + Fernet available + required → fallback OK.
- [ ] Boundary: لا `from utils import secret_store` in non-Configuration modules.

---

## 8. IdentityContext Blueprint (canonical — RESOLVED by Batch 7 / Batch 2 follow-up)

### 8.1 Fields (canonical — aligns with Database §12.1.8 + Architecture §6.4.1)

```
IdentityContext (Pydantic BaseModel، frozen=True):
  actor: str                  # required, sanitized, 1-256 chars
                              #   (renamed from prior `user` per Batch 7 alignment with Database §12.1.8 audit field name)
  actor_kind: ActorKind       # enum: USER | SYSTEM | SCHEDULER | RPC_CALLER | API_TOKEN
                              #   classifies the actor on whose behalf this request acts;
                              #   distinct from RoleProfile.name (the deployment-role of the process)
  scope: str                  # required, validated against RoleProfile.allowed_scopes
  ip: str | None              # IPv4/IPv6 string, None for non-RPC paths (local UI / scheduler / SYSTEM)
  request_id: str             # required (RPC request id; SYSTEM jobs use 'system:<job-name>:<run-id>')
  correlation_id: str         # required (cross-process tracing id; defaults to request_id at boundary
                              #            unless an upstream correlation already exists)
  role: Role                  # enum: standalone | server | client (deployment role of process)
  token_id: str | None        # optional — token registry ID for audit attribution; None for SYSTEM
  source: IdentitySource | None = None
                              # enum: rpc | local_ui | system | scheduler | maintenance
                              # observability annotation; not used for authorization
```

`ActorKind` enum (canonical — declared in Configuration & Identity per Architecture §7.4):
- `USER` — interactive human user (e.g., RPC request from a UI client).
- `SYSTEM` — Lifecycle / boot / shutdown / DR-drill jobs.
- `SCHEDULER` — APScheduler / cron-style job runs.
- `RPC_CALLER` — server-to-server / client API call (non-interactive).
- `API_TOKEN` — token-authenticated automation.

`IdentitySource` enum (operational annotation):
- `rpc` | `local_ui` | `system` | `scheduler` | `maintenance`.

### 8.2 Immutability

- `model_config = ConfigDict(frozen=True)`.
- مَحاولة mutation → `ValidationError`.
- Sub-objects (e.g., `ActorKind`, `Role`, `IdentitySource` enums) immutable by construction.

### 8.3 Validation

- `actor`: sanitized (per current `_sanitize_caller_user` pattern), length 1-256, non-empty.
- `actor_kind`: enum value.
- `ip`: valid IPv4/IPv6 OR `None`.
- `scope`: in `RoleProfile.allowed_scopes`.
- `request_id`: non-empty string.
- `correlation_id`: non-empty string.
- `role`: matches active RoleProfile.
- `source`: enum value if provided.

### 8.4 Construction by Communication boundary

```
# Communication middleware (FastAPI):
def construct_identity_from_request(request) -> IdentityContext:
    actor = sanitize_caller_user(request.headers.get('X-Caller-User'))
    scope = request.headers.get('X-Caller-Scope')  # required, F-003
    if not scope:
        raise HTTPException(400, "X-Caller-Scope required")
    request_id = request.headers.get('X-Request-ID') or new_uuid4_str()
    correlation_id = request.headers.get('X-Correlation-ID') or request_id
    
    return IdentityContext(
        actor=actor,
        actor_kind=ActorKind.USER,            # or ActorKind.RPC_CALLER / ActorKind.API_TOKEN per auth path
        scope=scope,
        ip=canonical_client_ip(request.client.host),
        request_id=request_id,
        correlation_id=correlation_id,
        role=current_role,
        token_id=resolve_token_id(authorization),
        source=IdentitySource.rpc,
    )
```

### 8.5 Construction for internal jobs (Lifecycle SYSTEM identity)

```
# Lifecycle scheduler / boot / DR-drill job:
identity = IdentityContext(
    actor='SYSTEM',
    actor_kind=ActorKind.SCHEDULER,           # or ActorKind.SYSTEM / ActorKind.MAINTENANCE per job
    scope=current_active_scope,
    ip=None,
    request_id=f'system:{job_name}:{run_id}',
    correlation_id=f'system:{job_name}:{run_id}',
    role=current_role,
    token_id=None,
    source=IdentitySource.scheduler,
)
```

`request_id` / `correlation_id` for SYSTEM jobs are deterministic strings minted by Lifecycle (the format `system:<job-name>:<run-id>` is canonical). They satisfy the "non-empty required" validation rule and integrate into Logging correlation without exposing user-identifiable data.

### 8.6 Propagation to Application Services

- Application Service receives IdentityContext as first parameter.
- Application Service propagates to Repository methods.
- لا extraction from ContextVar inside Application Service.

### 8.7 Propagation to Database audit context

- Per `02_database/future` §6.5 + §9.3 + §12.1.8 (RCG-003 / F-013 reconciliation):
- Application Service derives `AuditContext` from explicit `IdentityContext` via `AuditContext.from_identity(identity_ctx, operation=...)` (per §8a.5 below).
- Repository methods accept `audit_ctx: AuditContext` as a required keyword argument on every audit-bearing write (`insert` / `update` / `delete_soft` / `restore` / `batch_update` / `mark_notified_batch` / `purge_old`).
- Audit row writes use `audit_ctx.actor`, `audit_ctx.actor_kind`, `audit_ctx.ip`, `audit_ctx.scope`, `audit_ctx.correlation_id`, `audit_ctx.request_id`.
- Database NEVER reads ContextVar; `audit_ctx=None` → `MissingAuditContextError` (fail-close).

### 8.8 No direct ContextVar reads in Database / Services

- Static check: `current_user.get()` / `current_ip.get()` / `_current_scope_cv.get()` لا تَظهَر في Database / Services / Business Logic / UI modules.
- Allowed only في Communication middleware module.

### 8.9 Fail-closed missing scope / actor

- Missing required field at construction → `ValidationError`.
- Communication middleware catches → raises HTTPException 400.
- Internal jobs construct with explicit `actor='SYSTEM'` — لا default fallback.

### 8.10 Wildcard scope policy

- `scope='*'` allowed only via explicit caller intent.
- IdentityContext does NOT default to `'*'` — required field.
- Repository methods with `scope='*'` require explicit caller acknowledgment (e.g., `allow_cross_scope: bool` flag).

### 8.11 Where ContextVars allowed

- Communication middleware `_dispatch_sync` builds + sets ContextVars (current pattern preserved as boundary).
- ContextVars used **internally by middleware only** to support belt-and-suspenders pattern (R2-9 preserved).
- Repository / Service / Business Logic / UI receive `IdentityContext` parameter — لا ContextVar.get().

### 8.12 CI / static checks

- Forbidden imports outside Communication middleware:
  - `from utils.app_state import current_user, current_ip, _current_scope_cv`.
  - `current_user.get()`, `current_ip.get()`, `_current_scope_cv.get()`.
- Allowed in Communication middleware: `from utils.identity_context_provider import` (new module).

### 8.13 Acceptance tests

- [ ] IdentityContext frozen — mutation raises.
- [ ] Required field missing → ValidationError.
- [ ] Scope not in allowed_scopes → ValidationError.
- [ ] **`actor` (canonical name) replaces `user`** — IdentityContext exposes `actor` field; no remaining `user` field in active Configuration future Architecture / Blueprint examples (only Resolution Notes / migration shims).
- [ ] **`actor_kind: ActorKind` enum** present with at least `USER`, `SYSTEM`, `SCHEDULER`, `RPC_CALLER`, `API_TOKEN` values.
- [ ] **`correlation_id` required** — missing at construction → ValidationError.
- [ ] **`request_id` required** — missing at construction → ValidationError.
- [ ] Static check: no `current_user.get()` outside Communication migration shims + Logging-correlation reads.
- [ ] Static check: no `from utils.app_state import current_user` outside Communication migration shims.
- [ ] Audit row contains explicit `AuditContext`-derived fields (`actor`, `actor_kind`, `ip`, `scope`, `correlation_id`, `request_id`), not extracted ContextVars.

---

## 8a. AuditContext Blueprint (Batch 7 / Batch 2 follow-up — canonical companion to §8)

### 8a.1 Fields (canonical — aligns with Database §12.1.8 + Architecture §6.4.2)

```
AuditContext (Pydantic BaseModel، frozen=True):
  actor: str                  # required (same field as IdentityContext.actor)
  actor_kind: ActorKind       # required (same enum)
  ip: str | None              # nullable (same as IdentityContext.ip)
  scope: str                  # required (same as IdentityContext.scope)
  correlation_id: str         # required (carried verbatim from IdentityContext)
  request_id: str             # required (carried verbatim from IdentityContext)
```

`AuditContext` is the **subset** of `IdentityContext` that is durable in `history_log` audit rows. It does NOT carry `source` (operational annotation), `role` (deployment role of process), or `token_id` (transient auth metadata). The conversion is **lossless for audit purposes** — every audit-relevant `IdentityContext` field lives in `AuditContext` with the same name and type.

### 8a.2 Immutability

- `model_config = ConfigDict(frozen=True)`.
- مَحاولة mutation → `ValidationError`.
- Sub-objects (`ActorKind` enum) immutable by construction.

### 8a.3 Validation

- Same per-field rules as `IdentityContext` (§8.3): `actor` sanitized + non-empty + ≤256 chars; `actor_kind` enum; `scope` ∈ `RoleProfile.allowed_scopes`; `ip` valid IPv4/IPv6 or `None`; `correlation_id` + `request_id` non-empty.

### 8a.4 Canonical construction (the ONLY allowed path)

```
# Application Service derives AuditContext from explicit IdentityContext:
audit_ctx = AuditContext.from_identity(identity_ctx, operation='case.update')
```

`from_identity(identity_ctx, operation: str) -> AuditContext`:
- copies `actor` / `actor_kind` / `ip` / `scope` / `correlation_id` / `request_id` from `identity_ctx`;
- raises `ValidationError` if any required field is empty;
- returns a frozen `AuditContext`;
- the `operation` argument is recorded by the Application Service for its own logging / observability — it is NOT a field on `AuditContext`.

### 8a.5 Forbidden constructor paths (per Database §12.1.8 + RCG-003 / F-013)

- ❌ `AuditContext.from_communication_context()` — REMOVED (no ContextVar derivation).
- ❌ `AuditContext.from_context_var()` — REMOVED.
- ❌ Direct construction inside Database / Repository code — Database receives `audit_ctx` as a parameter, never builds it.
- ❌ Best-effort / silent-default `AuditContext(actor='User', ip=None, ...)` fabrication — fail-close instead.

### 8a.6 Database receives AuditContext explicitly

- Per `02_database/future` §6.5 + §12.1.8: every audit-bearing Repository write declares `audit_ctx: AuditContext` as a required keyword argument.
- `audit_ctx=None` → `MissingAuditContextError` (fail-close, raised by Database).
- Database fields populated directly from `AuditContext`: `history_log.user_id` ← `audit_ctx.actor`; `history_log.ip` ← `audit_ctx.ip`; `history_log.scope` ← `audit_ctx.scope`; `history_log.correlation_id` ← `audit_ctx.correlation_id`; `history_log.request_id` ← `audit_ctx.request_id`; `history_log.actor_kind` ← `audit_ctx.actor_kind` (per Database storage adapter).

### 8a.7 ContextVar discipline (parallel to §8.11 — Batch 7 explicit)

Allowed:
- (a) Communication middleware writes `IdentityContext`-shaped ContextVars **only as transitional shims** for current `history_db.current_user` / `current_ip` callers during migration. Removal-gated.
- (b) Logging correlation adapter reads a `correlation_id` ContextVar at log-emit time for log-line enrichment.

Forbidden:
- ❌ Database / Services / BL / UI reads ContextVars for audit input or authorization.
- ❌ `AuditContext` derivation from ContextVars in any consumer code path.

### 8a.8 Acceptance tests

- [ ] `AuditContext` frozen — mutation raises.
- [ ] Required field missing → ValidationError.
- [ ] Field shape matches Database §12.1.8: `actor` / `actor_kind` / `ip` / `scope` / `correlation_id` / `request_id`.
- [ ] `AuditContext.from_identity(identity_ctx, operation=...)` produces a valid AuditContext with all six fields populated from `identity_ctx`.
- [ ] `AuditContext.from_communication_context()` / `AuditContext.from_context_var()` constructors do NOT exist (CI grep static check).
- [ ] Repository write with `audit_ctx=None` raises `MissingAuditContextError` (fail-close per Database §12.1.8).
- [ ] Audit row contains explicit `AuditContext`-derived fields (no ContextVar extraction).
- [ ] Static check: `business_logic/` modules do NOT import or reference `IdentityContext` / `AuditContext` (BL is pure-deterministic per Cross-Cutting §19; identity-aware behavior receives `scope: str` only).

---

## 9. RoleProfile Blueprint

### 9.1 RoleProfile structure

```
RoleProfile (Pydantic BaseModel، frozen=True):
  name: str                                # 'standalone' | 'server' | 'client'
  required_settings: list[str]              # Registry keys required for this role
  required_secrets: list[str]               # SecretProvider keys required
  path_policy: PathPolicy                   # required dirs، write modes
  startup_behavior: StartupBehavior         # auto-start، Registry write
  communication_behavior: CommunicationBehavior  # bind vs connect
  database_behavior: DatabaseBehavior       # local vs remote
  allowed_scopes: list[str]                 # workspaces accessible
  capabilities: set[Capability]              # feature flags driven by role
```

### 9.2 Standalone profile

- `required_settings`: `database.host`، `database.database`، `database.user` (assuming PostgreSQL per Database/future).
- `required_secrets`: `database.password`.
- `path_policy`: local directories، own data folder.
- `startup_behavior`: optional auto-start.
- `communication_behavior`: NO RPC server، NO RPC client — direct Repository access via local Application Services.
- `database_behavior`: local PostgreSQL OR shared with single-machine deployment story.
- `allowed_scopes`: `['trademarks', 'law']` (Layer Map default).
- `capabilities`: `{LOCAL_UI, BACKUP_OPS, MIGRATIONS}`.

### 9.3 Server profile

- `required_settings`: `database.host`, `database.port`, `database.database`, `database.user`, `server.bind_host`, `server.bind_port`.
- `required_secrets`: `database.password`, `auth.bearer_token` (server-generated).
- `path_policy`: server data directory + staging directory.
- `startup_behavior`: auto-start common (frozen-only Registry write).
- `communication_behavior`: bind RPC server، LAN discovery.
- `database_behavior`: local PostgreSQL on server machine.
- `allowed_scopes`: from Configuration.
- `capabilities`: `{LOCAL_UI, BACKUP_OPS, MIGRATIONS, RPC_SERVER, LAN_DISCOVERY, MULTI_CLIENT}`.

### 9.4 Client profile

- `required_settings`: `client.server_url`, `client.fingerprint`.
- `required_secrets`: `auth.bearer_token` (received from server pairing).
- `path_policy`: minimal local directories.
- `startup_behavior`: optional auto-start.
- `communication_behavior`: connect to RPC server، long-poll change_log.
- `database_behavior`: NO local Database — all DB access via RPC.
- `allowed_scopes`: from server (via RPC).
- `capabilities`: `{LOCAL_UI, RPC_CLIENT}` (no MIGRATIONS، no MULTI_CLIENT — server only).

### 9.5 Required settings per role

- Registry queries `RoleProfile.required_settings` at boot.
- Missing required → boot abort with explicit field name + role name.
- Per-role validation runs after schema validation.

### 9.6 Required secrets per role

- SecretProvider receives required list at boot.
- Missing required secret → boot abort.

### 9.7 Path policies per role

- `PathPolicy`:
  - `required_dirs: list[str]` — must exist before boot.
  - `writable_dirs: list[str]` — Configuration writes here.
  - `staging_dirs: list[str]` — Services write here.
- Per-role policy applied at boot via `helpers.ensure_dirs()` equivalent.

### 9.8 Startup behavior per role

- `StartupBehavior`:
  - `auto_start_supported: bool`.
  - `auto_start_default: bool`.
- Lifecycle reads + applies via Registry write (per §17.3).

### 9.9 Communication behavior per role

- `CommunicationBehavior`:
  - `mode: 'none' | 'server' | 'client'`.
  - `requires_token: bool`.
  - `requires_tls: bool` (default True per F-26).
- Communication layer reads + initializes accordingly.

### 9.10 Database behavior per role

- `DatabaseBehavior`:
  - `mode: 'local' | 'remote' | 'none'`.
  - For 'local'/'remote': DatabaseConfig constructed with host accordingly.
  - For 'none' (client mode): NO database initialize — RPC only.

### 9.11 Whether standalone remains first-class

**Decision**: yes، first-class.
- Layer Map declares 3 modes.
- Standalone capability set distinct from server (no RPC server، simpler deployment).
- Standalone documented as supported single-PC office deployment.

### 9.12 How old role values migrate

- Legacy `app_config.json` field `role: 'standalone' | 'server' | 'client'` maps directly to RoleProfile name.
- لا migration needed for role values themselves.
- Schema migration handles field-level changes (e.g., `bind_host` rename).

### 9.13 How new roles added

- Add RoleProfile entry to declarative source.
- Bump schema version.
- Migration runner offers role transition path if relevant.
- لا code branches `if role == 'X'` outside RoleProfile capability checks.

### 9.14 How invalid role fails

- Role not in Registry → boot abort with explicit name + valid options.
- Role with missing required settings → boot abort with field list.
- Role with missing required secrets → boot abort with secret list.

### 9.15 Avoided

- ❌ Hardcoded `_REQUIRED_BY_ROLE` (current pattern). Registry-driven.
- ❌ Hardcoded `_PATH_FIELDS_BY_ROLE`. PathPolicy-driven.
- ❌ Scattered `if role == 'X'` checks. Capability-flag-driven.

### 9.16 Acceptance tests

- [ ] Adding role = Registry change only، لا code branches.
- [ ] Role with missing required setting → boot abort.
- [ ] Capability flag check passes for role with capability، fails for role without.
- [ ] Static check: لا hardcoded `if role == 'standalone'` outside RoleProfile capability resolution.

---

## 10. DatabaseConfig Injection Blueprint

### 10.1 DatabaseConfig construction

```
DatabaseConfig (Pydantic BaseModel، frozen=True):
  host: str                       # from local config OR shared config
  port: int = 5432                # default، configurable
  database: str                   # database name
  user: str                       # DB user
  password: SecretStr             # resolved via SecretProvider at construction
  pool_size: int = 10             # configurable
  connection_timeout: float = 5.0
  statement_timeout: float = 30.0
  schema: str = 'public'
  ssl_mode: str = 'prefer'        # PostgreSQL SSL mode
```

### 10.2 Fields included conceptually

- All required to construct PostgreSQL connection string.
- `password` resolved via SecretProvider (لا plaintext في source storage).
- Timeouts injected (per `02_database/future` §6.7).

### 10.3 How DB password secret resolved

- Configuration reads `database.password` reference key from Registry.
- SecretProvider.get(`database.password`) → `SecretStr` value.
- Wrapped in DatabaseConfig at construction.
- Database receives DatabaseConfig — `SecretStr` mask preserved.
- Database internal: `.get_secret_value()` only at PostgreSQL connect call (audit-logged).

### 10.4 How Lifecycle receives DatabaseConfig

- Boot sequence (per architecture §15):
  1. Configuration loads + validates.
  2. Configuration constructs DatabaseConfig.
  3. Lifecycle calls `database.initialize(database_config)`.

### 10.5 How Database receives DatabaseConfig

- Public API: `database.initialize(config: DatabaseConfig) -> None`.
- Database stores config in private singleton (per Database blueprint §6.1 constraint).
- لا Database module imports `from utils import app_config` — verified by CI.

### 10.6 How Database avoids importing config modules

- Static checks (per `02_database/future/01 §17`):
  - `from utils import app_config` in Database modules → CI fail.
  - `from utils import settings_db` in Database engine modules → CI fail.
  - `from utils import secret_store` in Database modules → CI fail.
  - `from utils import local_settings` in Database modules → CI fail.

### 10.7 How invalid DB config fails

- Pydantic validation at DatabaseConfig construction:
  - port out of range → ValidationError.
  - host empty → ValidationError.
  - password missing → SecretUnavailableError (before DatabaseConfig construction).
- Configuration boot aborts loud — Database not initialized.

### 10.8 How config changes that require restart handled

- `database.host`, `database.port`, `database.database`, `database.user`, `database.password` all marked `requires_restart=True` in Registry.
- Setting change via Configuration write API:
  - persists new value.
  - shows user "Restart required" notice.
  - لا live re-init of Database connection pool.
- Post-restart: Lifecycle reads new config + reconstructs DatabaseConfig.

### 10.9 How static checks prevent regression

- CI grep rules:
  - `from utils import app_config` in Database modules → fail.
  - `from utils import settings_db` in Database engine modules → fail.
  - `from utils.secret_store import` in Database modules → fail.
  - `from utils import local_settings` in Database modules → fail.
  - `_engine` or `_database_singleton` import outside Database modules → fail.

### 10.10 Acceptance checks

- [ ] Boot: `database.initialize(DatabaseConfig)` succeeds with valid config.
- [ ] Static check: no Configuration imports in Database modules.
- [ ] Type check: DatabaseConfig.password type = SecretStr.
- [ ] Static check: no plain `str` for password field.
- [ ] Validation: invalid port range → ValidationError.
- [ ] Pool exhaustion: pool_size from config respected.

---

## 11. CommunicationConfig / Token Blueprint

### 11.1 CommunicationConfig structure

```
CommunicationConfig (Pydantic BaseModel، frozen=True):
  role: Role                       # standalone / server / client
  server_url: str | None           # client-only
  fingerprint: str | None          # client TLS pinning
  bind_host: str | None            # server-only
  bind_port: int | None            # server-only
  tls_required: bool = True        # F-26 default
  bearer_token: SecretStr | None   # resolved via SecretProvider
  rate_limits: RateLimitsConfig    # per-IP، per-token
  request_timeouts: TimeoutsConfig
```

### 11.2 Server URL

- Stored in LocalMachineConfig (client mode) per §6.1.
- Validated via Pydantic URL type.
- Communication consumes via injection.

### 11.3 Role / profile

- `CommunicationConfig.role` injected from RoleProfile.
- Communication branches behavior based on role (server bind vs client connect vs none).

### 11.4 TLS required default

- `tls_required: bool = True` — F-26 invariant preserved.
- Plaintext HTTP refused on non-loopback unless explicit override.
- Override in dev mode only (env var or local config flag، logged loud).

### 11.5 Certificate fingerprint

- `fingerprint: str | None` — sha256-prefixed (e.g., `'sha256:abc...'`).
- Validated via Pydantic field validator (regex match).
- Communication client uses for `assert_fingerprint` TLS pinning.

### 11.6 Bearer token / token_id

- `bearer_token` resolved via SecretProvider with key `auth.bearer_token`.
- Server-side token registry: per-client tokens with `token_id` for audit.
- Token verification compares request bearer against active tokens.

### 11.7 Pairing token

- Generated by Communication on server pairing flow.
- Stored via SecretProvider with key `pairing.invite_token` (transient، TTL).
- Configuration provides storage; Communication owns generation + verification.

### 11.8 Token rotation

- Configuration `rotate_token(key='auth.bearer_token')`:
  1. Generate new value (cryptographic random، 32+ bytes).
  2. SecretProvider.set new value.
  3. Old value invalidated atomically.
  4. Publish rotation event.

### 11.9 Token cache invalidation

- Communication subscribes to rotation event.
- On event: clear in-process token cache.
- F-14 invariant preserved.

### 11.10 Missing token behavior

- Server boot without `auth.bearer_token` (and required by RoleProfile) → boot abort.
- Client boot without `auth.bearer_token` → boot abort + prompt re-pairing.

### 11.11 Invalid token behavior

- Request with missing/invalid token → 401 (Communication owns response).
- لا Configuration involvement at request time (Communication caches token).

### 11.12 No Communication-owned secret storage

- Communication consumes SecretProvider — لا direct file/registry secret storage.
- Communication's token cache is in-memory only، invalidated on rotation event.

### 11.13 No `_RemoteModule`-style role mutation

- Static check: `sys.modules.__setitem__` لا تَظهَر outside test infrastructure.
- Role determined at boot، propagated via injection — لا runtime sys.modules mutation.

### 11.14 Configuration / Communication / Eventing separation

- **Configuration** stores token (SecretProvider).
- **Communication** verifies token (caches in-memory).
- **Eventing** notifies rotation (cross-process if multi-process — open question §23).

### 11.15 Acceptance tests

- [ ] Token rotation: old token rejected immediately in next verification.
- [ ] Static check: لا `from utils.secret_store import` in Communication modules.
- [ ] Static check: لا `sys.modules.__setitem__` in production code.
- [ ] TLS required default True (F-26 preserved).
- [ ] Fingerprint validation rejects malformed values.

---

## 11a. ReadinessGateConfig Blueprint (Batch 7 / Batch 3 follow-up — canonical typed view)

### 11a.1 Purpose

`ReadinessGateConfig` is a typed view produced by `ConfigProvider` and consumed by Communication readiness middleware (per Communication Blueprint §24a.3) + Lifecycle Blueprint §10.8. It carries the per-state Retry-After defaults established by Batch 3 reconciliation (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`) so neither Communication nor Lifecycle holds magic constants in code.

### 11a.2 Fields (canonical — aligns with Communication Blueprint §24a.3 field names)

```
ReadinessGateConfig (Pydantic BaseModel، frozen=True):
  retry_after_starting_seconds: int = 5      # canonical default per Batch 3 reconciliation
  retry_after_stopping_seconds: int = 30     # canonical default per Batch 3 reconciliation
  retry_after_not_ready_seconds: int = 30    # canonical default per Batch 3 reconciliation (init_error / unrecoverable)
```

Field-naming note (Batch 7): the field names match Communication Blueprint §24a.3 verbatim (`retry_after_starting_seconds` / `retry_after_stopping_seconds` / `retry_after_not_ready_seconds`). The Batch 7 prompt's tentative naming `startup_retry_after_seconds` / etc. is **not adopted** because Communication Blueprint already references the existing names. Single source of truth = these names.

### 11a.3 Validation

- All three fields: `type=int`, `range=ge:1, le:600` (`retry_after_stopping_seconds` and `retry_after_not_ready_seconds`); `range=ge:1, le:300` (`retry_after_starting_seconds` — startup is shorter-lived).
- **Zero is FORBIDDEN** (zero would mean "retry immediately", defeating the gate; see Configuration Architecture §7.2 Forbidden list).
- All values immutable post-construction (frozen Pydantic).

### 11a.4 Defaults source of truth

Defaults exactly `5` / `30` / `30` per Batch 3 reconciliation (Communication Blueprint §24a.3 + Lifecycle Blueprint §10.8 + Communication Architecture §23.11). Operators may override via Configuration writes (per the SettingDefinition entries in §5.10.2); overrides are validated against the range rules above.

### 11a.5 Construction

`ConfigProvider.get_readiness_gate_config() -> ReadinessGateConfig` reads the three Registry values (`readiness.retry_after_starting_seconds` / `readiness.retry_after_stopping_seconds` / `readiness.retry_after_not_ready_seconds`) and returns a frozen typed view. Lifecycle composition root injects the typed view into Communication's `ReadinessGateMiddleware` constructor at boot.

### 11a.6 Consumer pattern (Communication readiness middleware)

```
# Communication / ReadinessGateMiddleware (per Communication Blueprint §24a.3):
class ReadinessGateMiddleware:
    def __init__(self, gate: ReadinessGateView, config: ReadinessGateConfig, ...):
        self._gate = gate            # Lifecycle-owned readiness state Protocol
        self._config = config        # Configuration-typed retry-after values
    
    def _envelope_for_state(self, state):
        if state == 'STARTING':
            return ('SERVER_STARTING', self._config.retry_after_starting_seconds)
        if state == 'STOPPING':
            return ('SERVER_STOPPING', self._config.retry_after_stopping_seconds)
        if state == 'NOT_READY':
            return ('SERVER_NOT_READY', self._config.retry_after_not_ready_seconds)
```

Communication does NOT hardcode the retry-after numbers; Configuration is the single source of truth. Lifecycle does NOT hold a parallel set of values.

### 11a.7 Ownership boundary (Batch 7 explicit)

| Concern | Owner |
|---------|-------|
| Retry-After **values** + validation + persistence + typed view | Configuration & Identity (this §11a + §5.10.2) |
| Readiness **state** (STARTING / STOPPING / READY / NOT_READY) | Lifecycle (per Lifecycle Architecture §21 + Lifecycle Blueprint §10.5–§10.8) |
| Route classification (PUBLIC_HEALTH / DIAGNOSTIC_CONDITIONAL / PROTECTED_BUSINESS / LEGACY_COMPATIBILITY) | Communication (per Communication Blueprint §24a) |
| 503 wire envelope (`error.code`, `Retry-After` header, `diagnostic_id`, `correlation_id`) | Communication (per Communication Blueprint §24a + Communication Architecture §23.11) |
| Diagnostics / observability | Logging (per Logging future §13.7 + §15.4) |

Configuration does NOT own readiness state. Configuration does NOT own route enforcement. Configuration does NOT own the wire envelope shape. Configuration ONLY owns the tunable values consumed by Communication.

### 11a.8 Forbidden under future

- ❌ Configuration declaring or owning **readiness state** (state = Lifecycle).
- ❌ Configuration declaring or owning **route enforcement** (route classification + 503 envelope = Communication).
- ❌ Communication holding hardcoded magic Retry-After constants in middleware code (must consume `ReadinessGateConfig`).
- ❌ Lifecycle holding a separate / parallel set of retry-after values (single source of truth = `ReadinessGateConfig` here).
- ❌ Multiple incompatible config-key namespaces (e.g., `lifecycle.retry_after_*` AND `communication.retry_after_*`) — canonical namespace = `readiness.*`.
- ❌ Defaults differing from Batch 3 (`5` / `30` / `30`) without an explicit Architecture amendment to Configuration §7.1 + Communication §23.11 + Lifecycle §10.8 simultaneously.
- ❌ Zero values (defeats gate purpose).

### 11a.9 Acceptance tests

- [ ] `ReadinessGateConfig` typed view exists in Configuration with the three fields (`retry_after_starting_seconds` / `retry_after_stopping_seconds` / `retry_after_not_ready_seconds`).
- [ ] Defaults exactly `5` / `30` / `30` (Batch 3 invariant).
- [ ] Frozen — mutation raises.
- [ ] Validation rejects zero / negative values.
- [ ] Validation rejects values above the documented bounded maximum.
- [ ] Communication `ReadinessGateMiddleware` consumes `ReadinessGateConfig` via DI; static check confirms no hardcoded `5` / `30` constants in middleware code.
- [ ] Lifecycle does NOT hold parallel retry-after values (CI grep against `07_lifecycle/` for `retry_after_starting_seconds` / etc. should find no Lifecycle-owned local constants).
- [ ] Operator override via Configuration write: changing `readiness.retry_after_starting_seconds` from `5` to `10` propagates to the next `ConfigProvider.get_readiness_gate_config()` call (immediate-apply, no restart required).

---

## 12. UI Settings Boundary Blueprint

### 12.1 SettingsPolicy object

```
SettingsPolicy (Pydantic BaseModel):
  editable_settings: list[SettingDefinitionView]
  readonly_settings: list[SettingDefinitionView]
  hidden_settings: list[SettingDefinitionView]
  current_role: Role
```

`SettingDefinitionView` = subset of SettingDefinition exposed to UI:
- `key`, `display_name`, `description` (i18n via UI catalog).
- `type`, `range`, `format` (for form rendering).
- `current_value` (or "•••" for secrets).
- `requires_restart`.
- `validation_error` (if last write failed).

### 12.2 UI gets field metadata from registry

- Configuration provides `get_settings_policy(role)` API.
- UI receives `SettingsPolicy` typed object.
- UI renders form fields based on metadata — لا hardcoded defaults / ranges.

### 12.3 UI submits write requests to Configuration API

```
ConfigWriteAPI.set(key, value, identity_ctx) -> WriteResult
```
- UI calls API with new value + IdentityContext.
- Returns success OR typed `ValidationError` / `OutOfRangeError` / etc.

### 12.4 UI receives typed validation errors

- Errors include `key`, `value`, `reason_code`, `details`.
- UI translates code via i18n catalog (UI / messages).
- لا pre-formatted Arabic strings from Configuration.

### 12.5 UI never writes files directly

- لا `open('local_config.json', 'w')` in UI handlers.
- Static check: لا `from utils import local_settings` / `from utils import app_config` in UI modules.

### 12.6 UI never reads raw secrets

- SettingDefinitionView.current_value for secrets = `'•••'` literal.
- UI cannot retrieve secret value via SettingsPolicy.
- Reveal action requires explicit Configuration API call (audit-logged، rate-limited).

### 12.7 UI displays secrets masked

- All secret fields rendered as password-style input.
- "Set" / "Unset" boolean shown.
- Rotation UI: "Rotate token" button → API call → "Rotated successfully" notice.

### 12.8 UI does not own role logic

- Role selection in first-run wizard captures user intent.
- Submission via Configuration write API.
- Validation owned by Configuration.
- Lifecycle reads role at boot, applies to runtime.

### 12.9 First-run wizard as presenter / controller only

- Wizard captures user input.
- Configuration validates + persists.
- Communication generates token.
- Lifecycle handles boot transition.
- لا late-wizard restart workaround.

### 12.10 Forbidden old patterns

- ❌ Settings window directly calling `update_atomic` / `local_settings.set` / `startup_manager.enable`.
- ❌ UI duplicating defaults (e.g., `if value is None: value = 30`).
- ❌ UI writing local/shared settings without Registry routing.
- ❌ UI calling `secret_store.encrypt()` directly.

### 12.11 Acceptance tests

- [ ] Static check: لا direct config module imports in UI.
- [ ] UI form fields generated from SettingsPolicy.
- [ ] Secret field renders as masked input.
- [ ] Validation error from Configuration → UI shows i18n message.
- [ ] First-run completes without restart (per §14).

---

## 13. Services & Jobs Config Boundary Blueprint

### 13.1 Service configs

- `ImportConfig`: batch_size، format detection thresholds.
- `BackupConfig`: retention_count، secondary_path، schedule.
- `SchedulerConfig`: intervals، timeouts.
- `NotificationConfig`: enabled per-PC، quiet hours، alert thresholds.

Each is a Pydantic BaseModel، injected at Service initialize.

### 13.2 Scope / current actor context for jobs

- Lifecycle constructs scheduler internal jobs' identity as `IdentityContext(actor='SYSTEM', actor_kind=ActorKind.SCHEDULER, source=IdentitySource.scheduler, scope=active_scope, request_id='system:<job-name>:<run-id>', correlation_id='system:<job-name>:<run-id>')` (per §8.5 + §6.4.3).
- Per-scope jobs iterate over `RoleProfile.allowed_scopes`، construct context per scope.

### 13.3 Internal SYSTEM IdentityContext

- `IdentityContextProvider.system_context(scope) -> IdentityContext` (or `IdentityContext.from_system(scope, job_name, run_id)` per Architecture §7.4).
- Used for: scheduler jobs، migration runners، startup tasks.
- Canonical fields: `actor='SYSTEM'`, `actor_kind=ActorKind.SYSTEM` (or `ActorKind.SCHEDULER` / `ActorKind.MAINTENANCE` per job), `ip=None`, `source=IdentitySource.system | IdentitySource.scheduler`, `request_id` and `correlation_id` minted deterministically as `'system:<job-name>:<run-id>'` (per §6.4.3 + §8.5).

### 13.4 Cache invalidation

- Services subscribe to settings change events.
- On change for relevant key: Service refreshes its config snapshot.
- Generation guard ensures stale-read detection.

### 13.5 No direct settings_db

- Static check: لا `from modules import settings_db` in Services.
- Services receive ServicesConfig via injection.

### 13.6 No direct app_config

- Static check: لا `from utils import app_config` in Services.

### 13.7 No raw config file reads

- Static check: لا `open('app_config.json', ...)` in Services.

### 13.8 Apply-immediately vs restart-required

- Registry declares per-setting.
- Apply-immediately: Service refreshes snapshot on event.
- Restart-required: Service ignores changes until next boot (Configuration logs warning if attempted runtime change).

### 13.9 Acceptance tests

- [ ] Static checks: no Configuration module imports in Services.
- [ ] Cache invalidation: setting change triggers Service refresh.
- [ ] SYSTEM context: scheduler jobs propagate IdentityContext to Repositories.

---

## 14. Startup / First-Run Blueprint

### 14.1 First-run detection

- Configuration loader checks for `local_config.json` existence at boot.
- Missing file OR file with `first_run_completed=False` → first-run mode.
- Missing required setting per role → first-run mode (re-trigger).

### 14.2 Role / profile selection

- First-run wizard presents role options based on RoleProfile Registry.
- User selects → captured as new LocalMachineConfig.role.
- Configuration validates required fields per role before persisting.

### 14.3 Required fields per role

- Wizard reads `RoleProfile.required_settings` + `required_secrets`.
- Renders form fields for each.
- Submit → Configuration validates all + atomic save.

### 14.4 Secret generation or capture

- Server role: generates `auth.bearer_token` via cryptographic random.
- Client role: captures token from pairing flow (Communication-driven).
- Standalone role: captures or generates as configured.
- All secrets stored via SecretProvider — لا plaintext in wizard memory beyond capture moment.

### 14.5 Token generation / capture

- Server: SecretProvider.generate(`auth.bearer_token`, length=32).
- Client: pairing protocol via Communication (server URL + invite code).
- All tokens encrypted on save.

### 14.6 Validation before persistence

- Wizard validates each field against Registry on entry (immediate feedback).
- Final submit: Configuration runs full schema validation.
- Failure → wizard displays errors، user retries.
- No partial save.

### 14.7 Atomic config save

- All fields written in single atomic operation:
  - LocalMachineConfig: tmp + os.replace (F-29 preserved).
  - SecretProvider: atomic backend write per secret.
- On any failure: rollback (restore previous state).

### 14.8 No late-wizard restart workaround

- Configuration loader detects role change in same boot:
  1. Wizard completes.
  2. Configuration reloads with new role.
  3. Lifecycle initializes layers with new config.
- لا `os.execvp` / `subprocess restart`.
- لا `_RemoteModule` sys.modules monkey-patch (anti-pattern from current MAIN-11).

### 14.9 Handoff to Lifecycle

- Wizard returns success → Lifecycle continues boot sequence.
- Boot sequence: validate config → load secrets → construct typed objects → inject into layers.

### 14.10 Cancel behavior

- User cancels wizard → Configuration writes nothing.
- Lifecycle aborts boot cleanly (no partial state).
- App exits via standard shutdown.

### 14.11 Recovery from partial first-run

- Detect: `local_config.json` exists but `first_run_completed=False` (sentinel set on full completion).
- Re-trigger wizard with prior values pre-filled.
- Allow user to complete or cancel.

### 14.12 Unsafe plaintext config prevention

- Wizard never writes plaintext secrets to local_config.json.
- All secrets encrypted before persistence.
- Static check: wizard code does NOT call `local_config.set('auth.bearer_token', ...)` directly.
- Audit log: first-run completion event recorded.

### 14.13 Acceptance tests

- [ ] First-run completes without app restart.
- [ ] Cancel wizard → no config persisted.
- [ ] Partial first-run → re-trigger on next boot.
- [ ] Wizard validates against Registry before persistence.
- [ ] All secrets encrypted on save (CI test scans for plaintext).
- [ ] Static check: لا `_RemoteModule` / `sys.modules` mutation.

---

## 15. Config Migration Blueprint

### 15.1 config_schema_version

- Top-level field in LocalMachineConfig + DB-backed shared settings.
- Pydantic Field with `description="Schema version for migration tracking"`.
- Incremented on every breaking schema change.

### 15.2 Forward-only migrations

- Migrations declared as ordered list: v1 → v2 → v3...
- لا downgrade path (consistent with Database/future §10.2).
- Backup-restore is rollback strategy.

### 15.3 Backup-before-migration

- Before migration runs:
  1. Copy `local_config.json` to `local_config.json.backup-v{from_version}`.
  2. Copy DB-backed settings (if migration affects shared) via Database backup primitive.
  3. SecretProvider entropy file backup.
- Verify backup integrity before proceeding.

### 15.4 Migration failure rollback

- Migration runs in stages — each stage atomic.
- Stage failure: restore from backup + boot abort loud.
- Manual recovery: operator overwrites with backup OR re-runs setup.

### 15.5 Renamed keys

- Migration entry: `RenameKey(old_key, new_key, transform_fn?)`.
- Transform function optional (e.g., type coercion).
- Old key removed after copy.
- Audit log entry recorded.

### 15.6 Removed keys

- Migration entry: `RemoveKey(key, deprecation_reason)`.
- Value archived in migration log (not destroyed).
- Future code references → fail-loud (UndefinedSettingError).

### 15.7 New required keys

- Migration entry: `AddRequiredKey(key, default_value_or_prompt)`.
- Default value applied automatically OR re-trigger first-run wizard for missing.

### 15.8 Secret migration

- Pre-F-27 envelopes (current legacy compat) supported via legacy decrypt + re-encrypt forward.
- Schema changes that affect secret namespace:
  - Rename: re-encrypt under new key، delete old.
  - Removal: delete from SecretProvider.
- Audit logged.

### 15.9 Local / shared split migration

- Setting that moves from local → shared:
  1. Read value from local file.
  2. Write to Database storage.
  3. Remove from local file.
  4. Audit log entry.
- Vice versa for shared → local.

### 15.10 Old app_config.json migration

- Single canonical migration v0 (current schema) → v1 (future schema).
- Splits old single-file config into:
  - LocalMachineConfig fields → local_config.json.
  - Shared fields → DB SettingsStorageRepository.
  - Secret fields → SecretProvider.

### 15.11 Old local_settings.json migration

- Map current keys (theme، START_ON_BOOT، notifications_enabled_on_this_pc) to new LocalMachineConfig.
- Forward-compatible (additive fields).

### 15.12 Old settings_db key migration

- Per-key migration based on Registry definitions.
- Validate each key against Registry post-migration.
- لا orphan keys retained.

### 15.13 Migration tests

- Migration test suite per version transition:
  - Sample old config → run migration → verify new config matches Registry.
  - Backup-restore test: simulated failure → backup restored.
  - Idempotency: running migration on already-migrated config = no-op.

### 15.14 Acceptance tests

- [ ] Migration backup created before migration starts.
- [ ] Migration failure → backup restored.
- [ ] Renamed key: old removed، new contains transformed value.
- [ ] Audit log entries for migration events.
- [ ] Idempotent: running migration twice = no double-effect.

---

## 16. Config Change / Cache Invalidation Blueprint

### 16.1 Immediate-apply settings

- Registry: `requires_restart=False`.
- Examples: theme، notification thresholds (per Configuration policy).
- On write: post-write hook fires → consumers refresh.

### 16.2 Restart-required settings

- Registry: `requires_restart=True`.
- Examples: role، database connection، token (rotation), TLS certs.
- On write: persist + UI displays "Restart required" notice.
- Runtime change ignored.

### 16.3 Generation counters

- Per-storage backend:
  - LocalMachineConfig: file mtime + version field.
  - SettingsStorageRepository: counter column (per `02_database/future` §7.4).
  - SecretProvider: per-key version.
- Counter increments on every write.

### 16.4 Synchronous post-write hook

- Storage backend fires hook synchronously after commit، before write returns.
- Configuration cache subscribers receive notification.
- Cache invalidated synchronously — لا async event delay.

### 16.5 Local cache invalidation

- Configuration maintains in-process cache of typed config objects.
- On post-write hook: cache entry for affected key invalidated.
- Next read reconstructs from storage.

### 16.6 Cross-process invalidation dependency

- **Multi-process scenario**: server + multiple connected clients running concurrently.
- Server-side change must propagate to clients.
- **Eventing primitive dependency** (per Manifest §4.11):
  - Configuration publishes change event via Eventing.
  - Clients subscribe.
  - Cross-process invalidation handled by Eventing primitive.

### 16.7 Eventing dependency declaration

> **Configuration does NOT design Eventing internally.**

Configuration-side requirements from Eventing primitive:
1. **Reliable publish** — config change event reaches all subscribers within bounded time.
2. **Typed event schema** — `ConfigChangeEvent(key، new_generation، scope?)`.
3. **At-least-once delivery** — duplicate events tolerable (idempotent invalidation).
4. **Subscriber registry** — Configuration registers subscribers at boot.
5. **Graceful degradation** — Eventing unavailable → cross-process invalidation logs warning، single-process invalidation still works.

### 16.8 What is BLOCKED until Eventing designed

- **Cross-process config change propagation** (server → client cache invalidation).
- **Multi-client token rotation propagation** (server rotates → clients clear cache).
- **Multi-client settings sync** (server updates threshold → all clients refresh).

These can be implemented after Eventing primitive is designed (per Manifest §3.2 + open question §23).

### 16.9 Token rotation events

- `SecretProvider.rotate(key)`:
  1. Generate new value.
  2. Store new value atomically.
  3. Publish `TokenRotatedEvent(key, new_generation)` via Eventing.
- Consumers (Communication) subscribe + clear cache.

### 16.10 Stale-read detection

- Reader captures generation snapshot.
- Subsequent read compares snapshot to current generation.
- Mismatch → reader knows cache may be stale.
- Pattern: Application Service captures gen + computes + verifies before write.

### 16.11 Rollback on invalid update

- Pre-write validation rejects invalid value.
- Storage transaction rolled back automatically.
- Cache not invalidated (still old value valid).
- لا partial commit.

### 16.12 Audit of config changes

- Every config write generates audit row via Database audit Repository (per Manifest §4.1).
- Audit fields:
  - `changed_by`: from IdentityContext.
  - `changed_ip`: from IdentityContext.
  - `key`: setting key.
  - `old_value` / `new_value`: masked if `is_secret=True`.
  - `change_type`: `'config_set' | 'config_rotate' | 'config_migrate'`.
  - `timestamp`: from DB clock.

Secret value rotations audit recorded as "rotated" without value.

### 16.13 Avoided

- ❌ Stale settings cache (synchronous hook + generation guard).
- ❌ Manual sync drift (Registry single source).
- ❌ Async-event-only without sync guarantee (synchronous hook is primary).
- ❌ Silent partial config update (atomic write).

### 16.14 Acceptance tests

- [ ] Generation counter increments atomically.
- [ ] Cache miss after write within same process.
- [ ] Restart-required setting: runtime change ignored، logged.
- [ ] Audit row generated for every config write.
- [ ] Eventing-disabled scenario: in-process invalidation still works.

---

## 17. Path Safety / Messages / StartupManager Split

### 17.1 path_safety

- **NOT owned by Configuration** — per Manifest §4.6 (Shared Foundation / File Safety).
- Configuration consumes for path validation:
  - Pydantic `field_validator` calls path_safety primitives.
  - LocalMachineConfig path fields validated via path_safety.
- Configuration does NOT duplicate path validation logic (no per-Configuration path regex).
- Path safety primitives:
  - `sanitize_user_filename`.
  - `is_safe_path`.
  - `normalize_path`.
- Static check: لا path validation regex inside Configuration modules.

### 17.2 messages

- **NOT owned by Configuration** — per Manifest §4.7 (UI / i18n).
- Configuration raises typed exceptions:
  - `ConfigError(code='ROLE_INVALID', context={role: 'X'})`.
  - `OutOfRangeError(code='RANGE_EXCEEDED', key='X', value=Y, min=Z, max=W)`.
- UI catches typed errors → translates via i18n catalog → displays user-facing string.
- Configuration modules:
  - Static check: لا `from utils import messages` in Configuration core.
  - لا hardcoded user-facing Arabic / English strings in Configuration.

### 17.3 startup_manager

- **Split** per Manifest §4.8:
  - Configuration owns preference (`StartupPreference` config object).
  - Lifecycle / Operations owns OS Registry write (winreg call).
- StartupPreference model:
  ```
  StartupPreference (Pydantic BaseModel):
    enabled: bool = False
    quoted_path: str | None  # resolved at write-time by Lifecycle
  ```
- Lifecycle reads StartupPreference at boot (frozen-only execution per current MAIN-11).
- Configuration core:
  - Static check: لا `import winreg` in Configuration core modules.
  - لا OS Registry mutations from Configuration.
- StartupManager (Lifecycle-owned utility):
  - reads StartupPreference.
  - writes / removes Registry entry.
  - frozen-only.
  - always-quote path (MAIN-11 invariant preserved).

### 17.4 Acceptance tests

- [ ] Static check: لا path validation regex in Configuration modules.
- [ ] Static check: لا `from utils import messages` in Configuration core.
- [ ] Static check: لا `import winreg` in Configuration core.
- [ ] StartupPreference change ≠ Registry write at preference-change time.
- [ ] Configuration error raises typed exception with code، not pre-formatted string.

---

## 18. Error / Failure / Recovery Blueprint

| Failure | Behavior | Owner | User-visible error path | Logging |
|---------|----------|-------|-------------------------|---------|
| **Invalid config** | fail-closed، boot abort | Configuration | native UI dialog (Lifecycle catches) + stderr | structured log + exception type |
| **Corrupt local file** | attempt backup restore، fail-closed if no backup | Configuration | native UI dialog + setup tool prompt | loud + corruption details |
| **Missing required field** | fail-closed، boot abort | Configuration | native UI dialog + field name + role | loud |
| **Missing required secret** | fail-closed، boot abort | Configuration / SecretProvider | native UI dialog + secret name + setup tool | loud |
| **Secret backend unavailable** | fail-closed if any required secret، degraded if all optional | SecretProvider | native UI dialog | loud + backend probe results |
| **Secret corrupted** (cache integrity fail) | fail-closed، boot abort | SecretProvider | native UI dialog + manual rotation guide | loud + secret key + corruption marker |
| **Invalid role** | fail-closed، boot abort | Configuration | native UI dialog + valid options list | loud |
| **Missing scope** (RPC) | 400 Bad Request | Communication middleware | RPC error response | structured log |
| **Invalid scope** | rejection at IdentityContext construction | Configuration / IdentityContextProvider | RPC error or UI error | structured log |
| **Token rotation failure** | abort rotation، old token retained | SecretProvider + Configuration | UI rotation dialog error | loud + audit entry |
| **Config migration failure** | restore backup، fail-closed | Configuration migration runner | native UI dialog + restore confirmation + setup tool | loud + migration version + failed step |
| **Settings storage unavailable** (DB down) | depends on requirement: fail-closed if DB required for boot | Database | native UI dialog (Lifecycle handles boot abort) | loud |
| **Shared settings unavailable** | degraded mode (use Registry defaults) + log loud | Configuration | optional UI banner | loud |
| **Cross-process invalidation unavailable** (Eventing down) | degraded mode (in-process cache works، cross-process stale possible) + log loud | Configuration / Eventing | optional UI banner | loud + Eventing health |
| **UI writes invalid value** | typed validation error returned to UI | Configuration write API | UI form validation message via i18n | INFO-level log |
| **DatabaseConfig invalid** | fail-closed، boot abort | Configuration | native UI dialog | loud + invalid field |

### 18.1 Fail-closed default

- Required configuration / secrets missing → fail-closed، loud abort.
- لا silent degradation for required.
- Optional missing → degraded mode، logged.

### 18.2 Logging integration

- Configuration emits structured log records.
- Logging & Diagnostics consumes + decides alert policy (per Manifest §4.1).
- Configuration does not call `event_bus.publish(ALERT_X)` directly.

### 18.3 User-visible error path

- Boot-time errors: native UI dialog (Windows MessageBoxW, current pattern preserved).
- Runtime errors: typed exception → UI catches → i18n catalog → user-facing message.

### 18.4 Recovery paths

- Backup restore for corrupt config files.
- Setup tool re-supply for missing secrets.
- Rotation tool for token issues.
- Migration rollback for failed migrations.

---

## 19. Testing Blueprint

| Guarantee | Test Type | What it proves | Required before coding? |
|-----------|-----------|----------------|-------------------------|
| Typed config validation | Unit + Integration | Pydantic models validate types، ranges، formats. | ✅ Yes |
| Invalid config fails boot | Integration | Invalid config → boot aborts loud. | ✅ Yes |
| Missing required secret fails boot | Integration | Required secret unavailable → boot aborts. | ✅ Yes |
| No plaintext secret file | Static / Security | CI scan for plaintext secret patterns in storage. | ✅ Yes |
| Token rotation invalidates old | Integration + Concurrency | Rotation → old token rejected immediately. | ✅ Yes |
| Database receives injected DatabaseConfig only | Static / Contract | Database boot with DatabaseConfig، no Configuration imports in Database. | ✅ Yes |
| No Database imports config modules | Static (CI grep) | لا `from utils import app_config` in Database. | ✅ Yes |
| Settings default defined once | Static | لا duplicated DEFAULTS outside Registry. | ✅ Yes |
| UI cannot bypass validation | Integration | UI write of invalid value → typed error returned. | ✅ Yes |
| Local/shared boundary enforced | Integration | Cross-store write rejected. | ✅ Yes |
| Secret masking in UI / logs | Static / Integration | No secret value in log output samples; UI displays masked. | ✅ Yes |
| IdentityContext required for audit | Integration | Audit row writes require explicit IdentityContext. | ✅ Yes |
| Scope missing fail-closed | Integration | RPC without X-Caller-Scope → 400. | ✅ Yes |
| Cross-scope read fails | Integration | Read with different scope rejected. | ✅ Yes |
| Config migration backup / rollback | Migration | Failed migration → backup restored. | ✅ Yes |
| First-run partial failure recovery | Integration | Wizard interrupted → re-trigger on next boot. | ✅ Yes |
| Startup preference split from Registry write | Integration | Setting change ≠ Registry write at change time. | ✅ Yes |
| Stale cache invalidation | Integration | Synchronous hook fires post-write. | ✅ Yes |
| Cross-process invalidation contract test | Contract | Configuration's Eventing dependency contract verified. | ✅ Yes |

### 19.1 Test categories

- **Unit**: Pydantic model validation، Registry lookup، typed object construction.
- **Integration**: full boot sequence، storage backends، migration runner.
- **Contract**: Database boundary، Communication boundary، UI boundary.
- **Static / CI grep**: forbidden imports، duplicated defaults، plaintext patterns.
- **Migration test**: per-version transition + backup-rollback.
- **Security test**: plaintext detection، secret leak in logs، token rotation atomicity.
- **Failure-injection test**: corrupt file، missing backend، DB down.

### 19.2 Test infrastructure prerequisites

- PostgreSQL test instance (shared with Database tests).
- Mock SecretProvider backend (encrypted file fallback for CI).
- Mock OS credential store (for DPAPI-dependent tests).
- Pydantic model fixtures.

---

## 20. Build Sequencing for Later Coding

### 20.1 Order

1. **SettingsDefinitionRegistry skeleton** + initial entries (subset for MVP).
2. **Typed config models** (Pydantic v2 BaseModel subclasses for DatabaseConfig، CommunicationConfig، LocalMachineConfig).
3. **LocalMachineConfig store** (atomic write + JSON backend + schema versioning).
4. **SecretProvider** (DPAPI primary backend + Fernet fallback + plaintext-prohibited).
5. **RoleProfile registry** (declarative profiles + capability flags).
6. **IdentityContext** (frozen Pydantic model + provider).
7. **DatabaseConfig injection contract** (integration with `02_database/future`).
8. **SettingsStorageRepository integration** (Configuration consumes Database adapter).
9. **Config migration framework** (forward-only + backup-before-migrate + version transitions).
10. **UI boundary adapter** (SettingsPolicy + ConfigWriteAPI).
11. **Communication token integration** (SecretProvider consumed by Communication).
12. **Services config injection** (per-service config types + injection at Service init).
13. **Cache invalidation** (synchronous post-write hooks + generation counters).
14. **First-run flow integration** (no late-wizard restart).
15. **Tests + static checks** (coverage of §19 acceptance matrix).

### 20.2 Why this order

| Step | Depends on | Must be proven before next |
|------|-----------|----------------------------|
| 1 | None | Registry skeleton typed، Pydantic v2 chosen. |
| 2 | 1 | Typed models validate Registry entries. |
| 3 | 2 | Local file read/write atomic + schema-versioned. |
| 4 | 3 | SecretProvider backends probe correctly، plaintext rejected. |
| 5 | 4 | RoleProfile registry queries work + capability flags. |
| 6 | 5 | IdentityContext immutable + validated. |
| 7 | 6 | DatabaseConfig constructed + injected to Database (per Database blueprint §6). |
| 8 | 7 | Configuration consumes Database SettingsStorageRepository contract. |
| 9 | 8 | Migration framework + per-version transitions. |
| 10 | 9 | UI consumes SettingsPolicy + ConfigWriteAPI. |
| 11 | 10 | Communication consumes SecretProvider + token rotation. |
| 12 | 11 | Services consume injected configs. |
| 13 | 12 | Sync hook + generation counter integrated across stores. |
| 14 | 13 | First-run flow consumed by Lifecycle. |
| 15 | All previous | Coverage matrix passes. |

### 20.3 What must NOT happen out of order

- ❌ SecretProvider before LocalMachineConfig store (entropy depends on local path).
- ❌ DatabaseConfig injection before SecretProvider (DB password needs SecretProvider).
- ❌ UI boundary before Registry (UI consumes Registry metadata).
- ❌ Migration framework before Registry (migrations operate on Registry-defined keys).
- ❌ Cross-process invalidation before single-process invalidation (the latter is foundation).
- ❌ First-run flow before all dependencies (wizard composes everything).

---

## 21. Forbidden Implementation Patterns

| Forbidden | Detection |
|-----------|-----------|
| `app_config.get()` outside Configuration internals | CI grep: `app_config.get` not in Configuration modules |
| Duplicated defaults | CI grep: `DEFAULT_X` constants outside Registry |
| UI writing config files directly | CI grep: `open('local_config.json', 'w')` in UI |
| Services reading raw config files | CI grep: `open('app_config.json', 'r')` in Services |
| Database importing app_config / local_settings / secret_store | CI grep: `from utils import app_config` in Database modules |
| Communication owning secret storage | CI grep: `from utils.secret_store import` in Communication writes |
| Plaintext fallback for required secrets | Runtime check: `is_required` + plaintext attempt → raise |
| ContextVar reads outside Communication boundary | CI grep: `current_user.get()` outside `communication/middleware/` |
| Hidden global active scope | CI grep: `_active_scope` global |
| Role if-statements scattered across modules | CI grep: `if role == 'standalone'` outside RoleProfile capability resolution |
| Hardcoded role required fields | CI grep: `_REQUIRED_BY_ROLE` |
| Hardcoded setting ranges in UI | UI form fields must read from SettingsPolicy |
| settings_db as source of meaning | CI grep: `from modules.settings_db import DEFAULTS` |
| messages imported by Configuration core | CI grep: `from utils import messages` in Configuration core |
| winreg imported by Configuration core | CI grep: `import winreg` in Configuration core |
| Path validation duplicated | CI grep: path regex outside path_safety usage |
| Config migration without backup | Static check: migration runner imports backup primitive |
| Token logged or displayed raw | CI grep: secret value patterns in log output samples |
| Setting write without generation increment | Storage Repository contract test |
| Event-only cache invalidation without synchronous local | Configuration sync hook test |

---

## 22. Decisions Made in This Blueprint

| Decision | Choice | Why | Risk | Acceptance test |
|----------|--------|-----|------|-----------------|
| **Typed config stack** | Pydantic v2 + SecretStr + Field constraints | Eliminates raw dict drift، built-in validation، schema generation، secret masking | Pydantic v2 dependency size + breaking from v1 | Static check: لا v1 patterns; type-checks at boundaries |
| **Registry structure** | Single declarative SettingsDefinitionRegistry loaded at boot، immutable | Single source of truth for keys/defaults/ranges/ownership | Adding setting requires Registry edit | Static check: لا duplicated defaults outside Registry |
| **Local store format** | JSON behind LocalConfigStorage typed contract | Continuity مع current local_settings + atomic write preserved | Format change requires migration | Atomic write test + corruption recovery test |
| **Shared settings storage** | SettingsStorageRepository (Database) per `02_database/future` §7.4 | Configuration consumes Database adapter، single owner per Manifest §4.5 | Coupling مع Database/future | Cross-store boundary test |
| **Secret backend strategy** | DPAPI primary (Windows initial) + Fernet fallback + plaintext PROHIBITED for required | Eliminates Tier 3 plaintext gap، preserves F-004 / F-27 / F-027 invariants | Cross-platform OS store deferred | Plaintext rejection test + backend probe test |
| **Plaintext policy** | Prohibited for required secrets | Closes security gap | Dev workflow may require explicit env override | Static check + runtime check + frozen build override block |
| **IdentityContext strategy** | Explicit immutable Pydantic frozen model، passed through contracts | Eliminates hidden globals، required by `02_database/future` §6.5 | Refactor wide | لا `current_user.get()` outside Communication boundary |
| **RoleProfile model** | Declarative registry + capability flags | Eliminates hardcoded `_REQUIRED_BY_ROLE` | Adding role = Registry edit | Capability flag test |
| **DatabaseConfig injection** | Configuration produces، Lifecycle injects، Database consumes | Required by `02_database/future` §6 | Boot sequence ordering | Static check: لا config imports in Database |
| **Communication token integration** | SecretProvider + rotation event + cache invalidation | F-14 invariant preserved | Eventing dependency for cross-process | Token rotation test |
| **UI settings boundary** | SettingsPolicy + ConfigWriteAPI، typed errors | UI does not own meaning | UI must adapt to Registry-driven forms | Static check + i18n integration |
| **Services config boundary** | Per-service typed configs + injection at init | لا direct config / settings_db access | Migration cost for current direct-access patterns | Static check |
| **Migration approach** | Forward-only + backup-before-migrate + per-version transitions | Eliminates "no schema versioning" gap | Migration tooling complexity | Migration failure test → backup restored |
| **Cache invalidation approach** | Synchronous local hook primary + Eventing for cross-process (deferred) | Sync invalidation works without Eventing primitive ready | Cross-process invalidation blocked until Eventing | Single-process invalidation test |
| **First-run approach** | No late-wizard restart، wizard → validate → Lifecycle continues | Eliminates MAIN-11 anti-pattern | Lifecycle redesign required | First-run completes without restart test |
| **Static enforcement** | CI grep rules + import linter + runtime checks | Forbidden patterns detected pre-merge | CI investment | All forbidden patterns in §21 enforced |

---

## 23. Remaining Open Questions

| Question | Why not decidable now | What evidence resolves it | Blocks coding? | Owner |
|----------|----------------------|---------------------------|----------------|-------|
| **Cross-process config propagation / Eventing dependency** | Configuration depends on Eventing primitive design (Manifest §4.11). Cross-process invalidation can't be implemented until Eventing API stable. | Eventing primitive design completion. | **Yes** for cross-process invalidation feature. **No** for single-process Configuration coding. | Eventing primitive design team. |
| **Pydantic v2 specific version pin** | Pydantic v2 minor versions may have breaking changes. Pin range needs validation against Python version + dependencies. | Dependency resolution test on target Python + platform. | No (architecture decision Pydantic v2 stands). | Implementation team. |
| **Cross-platform OS credential backend** | Initial scope = Windows. Cross-platform target deferred (per `06 architecture` §21). | Cross-platform deployment requirement. | No (Windows-only initial، Fernet fallback works elsewhere). | Operations + Lifecycle. |
| **Standalone future support refinements** | Architecture says first-class، but capability bundle may simplify. | Product / UX evidence. | No (architecture default sufficient for initial). | Product. |
| **Enterprise vault integration (HashiCorp / AWS Secrets Manager)** | Out of current scope. | Enterprise customer requirement. | No (deferred). | Operations / Sales. |
| **Migration tooling specifics (custom vs library)** | Architecture says forward-only + backup-before. Tooling implementation deferred. | Implementation phase trial. | No (architecture-level OK). | Implementation team. |
| **Audit retention period for config changes** | Audit storage retention policy not finalized. | Legal / compliance review. | No (default = same as Database audit retention). | Configuration + Legal. |
| **Per-user (multi-user-per-machine) identity model** | Initial scope = single-user-per-machine. | Multi-user UX requirement. | No (initial scope). | Product. |
| **Dev mode plaintext escape valve specifics** | Architecture decision: dev mode override allowed via env var. Specifics (which env var name، scope of override، audit policy) deferred. | Implementation team specification. | No (architecture default sufficient). | Implementation team. |
| **Static enforcement tooling choice** | CI grep vs import-linter vs custom linter. | Implementation phase choice. | No (acceptance criteria specified، tooling deferred). | Implementation team. |

---

## Review Notes Before Coding

> **هذه ملاحظات مُراجَعَة قَصيرَة مَكتوبَة قَبل الانتِقال للطبقة التالية. يَجِب أن يَقرأها أَيّ coding worker قَبل بَدء التَنفيذ. لا يَجوز تَجاوُزها أَو تَخفيفها.**

### Note 1 — Pydantic v2 dependency note

- عند بَدء التَنفيذ، يَجِب **تَثبيت dependency الخاصَّة بـ Pydantic v2 صَراحَةً في `requirements.txt`** (مثلاً `pydantic>=2.0,<3.0`).
- لو تم استِخدام `BaseSettings` (Pydantic Settings)، **يَجِب الانتِباه** أن إعداداته في Pydantic v2 **قَد تَتَطَلَّب dependency منفصلَة** مثل `pydantic-settings` (تم نَقلها خارج core في v2). يَجِب التَحَقُّق + تَثبيتها صَراحَةً.
- **لا يَجوز للعامل** أن يَكتَشِف هذه النِقطَة أثناء التَنفيذ أَو يَختار نُسخَة عَشوائية. يُحَدِّد الـ pin range قَبل بَدء أَي coding step.
- Pin verification = pre-coding step: تَشغيل dependency resolution test على target Python + platform (per §23 open question).

### Note 2 — Eventing dependency note

- **لا تَبدأ ميزات cross-process قَبل تَصميم Eventing primitive** (per Manifest §4.11 + architecture §21 + this blueprint §16.6-§16.8).
- الميزات التي تَعتَمِد على Eventing تَشمَل:
  - **multi-client settings sync** (server يُحَدِّث threshold → كل clients تُجَدِّد cache).
  - **token rotation propagation across clients** (server rotates → كل clients تَمسَح token cache، F-14 cross-process equivalent).
  - **cross-process cache invalidation** (لكل setting change عابِر-process).
- Configuration **يُحَدِّد العَقد المَطلوب من Eventing** (per §16.7):
  - reliable publish + bounded delivery time.
  - typed event schema (`ConfigChangeEvent` / `TokenRotatedEvent`).
  - at-least-once delivery (idempotent invalidation).
  - subscriber registry.
  - graceful degradation if Eventing unavailable.
- **لكنه لا يَملِك تَصميم Eventing داخله** — Eventing primitive مَملوك Shared Foundation / Eventing horizontal owner (Manifest §3.2).

### Note 3 — Single-process coding boundary

- بَعد اعتِماد هذا الـ Blueprint، **يُمكِن بَدء تَنفيذ Configuration & Identity لمَسار single-process / local behavior** فَوراً:
  - SettingsDefinitionRegistry skeleton + initial entries.
  - Pydantic v2 typed config models.
  - LocalMachineConfig store (atomic write + JSON backend).
  - SecretProvider (DPAPI + Fernet backends).
  - RoleProfile registry.
  - IdentityContext + IdentityContextProvider.
  - DatabaseConfig injection contract.
  - SettingsStorageRepository integration.
  - Config migration framework.
  - UI boundary (SettingsPolicy + ConfigWriteAPI).
  - Communication token integration (single-process).
  - Services config injection.
  - **Synchronous local cache invalidation** (post-write hook، per §16.4-§16.5).
  - First-run flow.
  - Static enforcement rules.
- **لكن أي behavior يَتَطَلَّب propagation بين أَكثر من process / client يَجِب أن يَبقى BLOCKED حَتى اعتِماد Eventing/future**:
  - cross-process invalidation حَلَقَة blocked.
  - multi-client token rotation event subscriber blocked.
  - cross-machine settings sync blocked.
- الـ Configuration code يُكتَب بحيث يَدعَم Eventing-future integration without rewrite — Eventing dependency مُعرَّف كـ optional contract، الـ single-process implementation تَعمَل بدونه.

### Note 4 — Do not weaken approved decisions

- **لا يَتِم تَخفيف القَرارات المُعتَمَدَة أثناء التَنفيذ** بأَيّ شَكل من الأَشكال. Coding worker لا يَملِك صَلاحية تَعديل architecture decisions — يَلتَزِم بها أَو يَطلُب re-review.
- خاصَّةً، القَرارات التالية **مَحفوظَة nominally**:
  1. **Pydantic v2 typed config direction** (§4) — لا يَتِم استِبدالها بـ dataclasses أَو attrs أَو ad-hoc dict أثناء التَنفيذ.
  2. **SettingsDefinitionRegistry as single source of truth** (§5) — لا يَتِم تَكرار defaults / ranges خارج Registry.
  3. **Plaintext PROHIBITED for required secrets** (§6.3 + §7.6) — لا silent fallback، لا Tier 3 plaintext، لا "WARNING + continue" path. Dev override فقط عبر env var + non-frozen + non-required + audit log.
  4. **Explicit IdentityContext** (§8) — لا ContextVar reads خارج Communication boundary، لا hidden global active scope، لا default user fallback.
  5. **DatabaseConfig injection** (§10) — Database لا يَستورِد Configuration modules تحت أَيّ ظَرف. Static checks مَفروضَة (§21).
  6. **No direct Database imports of config modules** (§3.9 + §10.6 + §10.9 + §21) — لا `from utils import app_config / settings_db / secret_store / local_settings` في Database code.
- لو الـ coding worker يَكتَشِف عائق سُلوكي يَجعَل تَنفيذ القَرار صَعباً، **يُوَقِّف التَنفيذ + يَطلُب re-review على architecture / blueprint level**. **لا يَخفِف القَرار صامِتاً**.

---

## 24. Closure

### 24.1 Status

`01_configuration_identity_implementation_blueprint.md` = جاهز للمُراجَعَة.

الملف:
- ✅ يَتَّخِذ implementation decisions strong مع justification.
- ✅ يَلتَزِم بـ architecture مُعتَمَدَة + Database/future + Manifest + Architecture Rules.
- ✅ يَفصِل بين guarantee و implementation لكل decision.
- ✅ كل decision له risk + acceptance test.
- ✅ open questions كُلّها مع reason + resolution path + ownership.
- ✅ Eventing dependency declared، NOT designed inside Configuration.

### 24.2 Decisions ready for coding after approval

- Pydantic v2 typed config stack.
- SettingsDefinitionRegistry single source.
- LocalMachineConfig JSON store with atomic write.
- SecretProvider DPAPI primary + Fernet fallback + plaintext PROHIBITED.
- IdentityContext immutable frozen model.
- RoleProfile declarative registry.
- DatabaseConfig injection contract.
- SettingsStorageRepository integration with Database/future.
- Config migration framework (forward-only + backup).
- UI boundary via SettingsPolicy + ConfigWriteAPI.
- Communication token integration via SecretProvider.
- Services config injection.
- Single-process cache invalidation (synchronous hook).
- First-run without late-wizard restart.
- Static enforcement rules (§21).

### 24.3 What is BLOCKED until external decisions

- **Cross-process config propagation**: depends on Eventing primitive design.
- **Cross-platform OS credential backend**: depends on cross-platform deployment requirement.
- **Enterprise vault integration**: depends on enterprise customer scope.

These do NOT block initial Configuration & Identity coding. They are deferred features.

### 24.4 Other layers to consult before implementation

- **Eventing primitive design** (cross-process invalidation contract).
- **Lifecycle/future** (boot sequence + injection orchestration + first-run handoff).
- **Communication/future** (token retrieval contract، middleware boundary، rotation event subscriber).
- **UI/future** (SettingsPolicy consumption، first-run wizard architecture، error i18n).
- **Logging/future** (Configuration's Logging integration for redaction policy).

### 24.5 Coding can start after approval، EXCEPT for cross-process features

**Approved single-process Configuration coding can proceed immediately after approval.**

Cross-process features (multi-client cache sync، cross-machine token rotation) require Eventing primitive design first.

### 24.6 Confirmation

- ✅ no application code modified.
- ✅ no `current/` reports modified.
- ✅ no `02_database/future` files modified.
- ✅ no governance files modified.
- ✅ exactly one file created: `layers/06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md`.
- ✅ no migration scripts، config schemas as code، secrets migration scripts، or settings UI implementation written.

---

> **`06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md`** = bridge between architecture and coding. القَرارات strong، الـ justifications مَربوطَة بـ evidence، الـ guarantees مَحفوظَة، الـ anti-patterns مُحَدَّدَة، الـ Eventing dependency مُعلَنَة بدون design داخلي.
>
> **يَنتَظِر اعتِماد المُستَخدِم قَبل بَدء أَيّ implementation step.**

---

## Batch 7 Configuration & Identity Follow-up Resolution Notes

These notes document the closure of three Configuration & Identity follow-ups created by earlier resolved batches (Batch 6 / Batch 2 / Batch 3). Each note explains what was missing, why, the chosen canonical decision, and the exact files / sections changed. No code, no tests, no `current/` reports, no Business Logic / Database / Communication / Lifecycle future files modified.

### DatePolicy.input_prefixes Resolution

**Problem**: Batch 6 (RCG-004 / F-018) added the canonical Business Logic policy field `DatePolicy.input_prefixes: tuple[str, ...]` with default `("Due:", "NEW DEADLINE:", "Renewal Date:")` (per BL Architecture §6.3 + BL Blueprint §13.1 + §8.4 group 11 + §8.4a). But Configuration & Identity future did not register this setting in `SettingsDefinitionRegistry` or the `ConfigProvider` typed-output list. A coding worker following only Configuration future would not produce a `DatePolicy` instance carrying `input_prefixes`; BL would have to fall back to a hardcoded default, defeating the policy-driven discipline.

**Root cause**: Configuration future Architecture §6 / §7 listed typed config outputs (`DatabaseConfig`, `CommunicationConfig`, etc.) but did not enumerate `DatePolicy` explicitly. The Blueprint's SettingsDefinitionRegistry (§5) had the framework for adding entries but did not list the `date.*` keys for first implementation. When Batch 6 resolved F-018 by adding `DatePolicy.input_prefixes` in BL, the Configuration follow-up was deferred (per Batch 6 audit residual #1) — Batch 7 closes it.

**Options considered**:
1. Register `DatePolicy.input_prefixes` (and the rest of the `DatePolicy` fields) in Configuration Registry with the Batch 6 canonical default. **Chosen.** Closes the follow-up; matches Manifest §4.5 (Configuration owns setting definitions + defaults + validation); BL consumes typed `DatePolicy` per its existing contract.
2. Leave Configuration silent + let BL hold the canonical default in code. **Rejected** — violates the "no hardcoded prefix lists in parser code outside policy defaults / tests" rule established by BL Blueprint §8.4a; defeats the Batch 6 closure of F-018.
3. Move prefix tolerance into UI / i18n catalog. **Rejected** (also rejected at Batch 6 level) — prefixes are an *input parsing* concern, not a *display* concern.

**Chosen decision**: register `date.input_prefixes` in `SettingsDefinitionRegistry` (Blueprint §5.10.1) with default `("Due:", "NEW DEADLINE:", "Renewal Date:")` exactly preserving Batch 6 / BL Blueprint §8.4a. Add `DatePolicy` to `ConfigProvider` typed outputs (Architecture §7.1) with all five `DatePolicy` fields enumerated. Validation rules: tuple of non-empty strings, no secrets, no raw regex. Locale extension (Arabic prefixes) is a Configuration data change, not parser code change. UI display labels remain UI / i18n catalog (Manifest §4.7).

**Why this decision**: (a) closes the Batch 6 follow-up cleanly; (b) makes the canonical setting key explicit (`date.input_prefixes`); (c) preserves the canonical default verbatim; (d) makes locale extension testable (Configuration data change → BL parser picks up new tuple without code change); (e) preserves UI/parser ownership boundary.

**Files / sections changed**:
- `00_configuration_identity_future_architecture.md` §7.1 — `ConfigProvider` typed outputs extended with `DatePolicy` (5 fields incl. `input_prefixes` default `("Due:", "NEW DEADLINE:", "Renewal Date:")`); explicit ownership clarification (Configuration owns values; BL owns parser semantics; UI / i18n owns display labels).
- `00_configuration_identity_future_architecture.md` §7.2 — `SettingsDefinitionRegistry` "Required first-implementation registry coverage" subsection added; enumerates the five `date.*` keys + the three `readiness.*` keys with type / default / range / ownership / `requires_restart` / `is_secret`.
- `01_configuration_identity_implementation_blueprint.md` §5.10.1 — full SettingDefinition entries for `date.format_priority`, `date.excel_epoch_base`, `date.locale_months`, `date.two_digit_year_cutoff`, **`date.input_prefixes`** (with full default + validators + ownership + ui_visibility + audit_policy + description); forbidden-outcomes list (no hardcoded BL prefixes, no regex, no UI display labels mirrored).

**Cross-layer impact**:
- **Configuration & Identity**: full Registry coverage for `DatePolicy` + typed view declared.
- **Business Logic**: BL Blueprint §13.1 / §8.3 / §8.4a already declares `DatePolicy.input_prefixes`; Configuration now produces this typed view via `ConfigProvider`. No BL future edits needed in Batch 7 (BL Blueprint already approved per Batch 6).
- **UI**: i18n catalog continues to own display labels; no UI dependency on `date.input_prefixes`.
- **Database**: Configuration's typed-policy production pattern unchanged; `SettingsStorageRepository` validates `date.input_prefixes` writes against Registry as it does for any setting key.
- **Services & Jobs**: `SettingsAwarePolicyProvider` returns the typed `DatePolicy` to Application Services as before.
- **Communication / Lifecycle / Logging / Cross-Cutting**: no impact.

**Verification**: grep `date.input_prefixes` in `06_configuration_and_identity/future/` shows it active in Architecture §7.1 + §7.2 + Blueprint §5.10.1. grep `("Due:", "NEW DEADLINE:", "Renewal Date:")` confirms canonical default preserved verbatim. grep `DatePolicy` confirms typed view declared in Configuration as well as cross-referenced from BL.

**Residual risk**: none for first-implementation. Future locale additions (Persian, German, etc.) are Configuration data changes; no code change required.

---

### IdentityContext / AuditContext Resolution

**Problem**: Batch 2 (RCG-003 / F-013) resolved that Database must receive explicit `AuditContext` and must NOT read ContextVars as authority. Database Blueprint §6.5 + §12.1.8 declared the canonical AuditContext shape (`actor`, `actor_kind`, `ip`, `scope`, `correlation_id`, `request_id`). Batch 2 audit residual #3 explicitly tracked: "Configuration & Identity Blueprint confirmation that `IdentityContext` + `AuditContext` typed dataclasses are formally declared with the field shape per Database §12.1.8". Configuration future Blueprint §8 declared `IdentityContext` with field name `user` (not `actor`), no `actor_kind`, no `correlation_id`, and `request_id` as optional. There was no `AuditContext` blueprint at all. Communication / Services / Database / Lifecycle could each have invented slightly different DTOs.

**Root cause**: Configuration Blueprint §8 was authored before Database Batch 2 reconciliation. The field name `user` was current-code-aligned but does not match the audit-table column naming established by Database §12.1.8 (`actor` + `actor_kind`). Batch 2 resolved the Database side without retroactively updating Configuration; Batch 7 closes that follow-up.

**Options considered**:
1. Rename `user → actor`, add `actor_kind` enum, add required `correlation_id`, mark `request_id` required, and add a parallel `AuditContext` blueprint section in Configuration Blueprint. **Chosen.** Aligns with Database §12.1.8 verbatim; preserves all existing IdentityContext consumers via the rename + new fields; introduces `AuditContext` as the canonical typed contract owned by Configuration & Identity per Manifest §4.12.
2. Keep `user` field name in Configuration + accept the field-name mismatch with Database. **Rejected** — Database §12.1.8 + Database §6.5 stores `actor` as the audit column name; consumers reading both files would face a translation layer with no architectural reason.
3. Move `AuditContext` ownership to Database. **Rejected** — Database receives `audit_ctx` as data (per Batch 2); the *typed dataclass* + identity / scope semantics belong to Configuration & Identity per Manifest §4.12. Moving the contract type to Database conflates "consumer of the data" with "owner of the type".

**Chosen decision**: Configuration Blueprint §8 fully reframed with the canonical `IdentityContext` shape (`actor`, `actor_kind: ActorKind`, `scope`, `ip`, `request_id` required, `correlation_id` required, `role`, `token_id`, `source`); new §8a added declaring the canonical `AuditContext` shape (`actor`, `actor_kind`, `ip`, `scope`, `correlation_id`, `request_id`) with `AuditContext.from_identity(identity_ctx, operation=...)` as the only allowed constructor; ContextVar discipline restated (allowed only as Communication migration shims + Logging-correlation reads); forbidden constructor paths (`AuditContext.from_communication_context()`, `AuditContext.from_context_var()`) listed verbatim per Database §12.1.8. Architecture §6.4 expanded with §6.4.1 (IdentityContext canonical), §6.4.2 (AuditContext canonical), §6.4.3 (boundary adapters), §6.4.4 (ContextVar discipline), §6.4.5 (risks), §6.4.6 (acceptance tests). Architecture §7.4 IdentityContextProvider updated to mention both typed dataclasses + ActorKind / IdentitySource enums + the canonical conversion factory.

**Why this decision**: (a) closes Batch 2 audit residual #3 explicitly; (b) eliminates field-name drift between Configuration future and Database future; (c) makes `AuditContext.from_identity(...)` the single canonical path that Application Services use to derive audit context from explicit identity; (d) keeps Configuration & Identity as the single owner of typed identity / audit dataclasses per Manifest §4.12; (e) makes BL's purity invariant testable (BL does NOT consume `IdentityContext` / `AuditContext` — pure-deterministic per Cross-Cutting §19).

**Files / sections changed**:
- `00_configuration_identity_future_architecture.md` §6.4 — full rewrite as "canonical — RESOLVED by Batch 7 / Batch 2 follow-up" with §6.4.1 (IdentityContext), §6.4.2 (AuditContext), §6.4.3 (boundary adapters), §6.4.4 (ContextVar discipline), §6.4.5 (risks), §6.4.6 (acceptance tests).
- `00_configuration_identity_future_architecture.md` §7.4 — IdentityContextProvider extended to own both `IdentityContext` and `AuditContext` typed dataclasses + `ActorKind` + `IdentitySource` enums; canonical factories enumerated (`from_communication`, `from_system`, `AuditContext.from_identity`); forbidden constructor paths listed.
- `01_configuration_identity_implementation_blueprint.md` §8.1 — fields canonical-aligned: `user → actor`; added `actor_kind: ActorKind`, `correlation_id: str` (required), `request_id` upgraded to required; added `ActorKind` enum (USER / SYSTEM / SCHEDULER / RPC_CALLER / API_TOKEN); preserved `role`, `token_id`, `source`.
- `01_configuration_identity_implementation_blueprint.md` §8.3 — validation rules updated for the renamed + new fields.
- `01_configuration_identity_implementation_blueprint.md` §8.4 — Communication boundary construction example updated to use `actor=` / `actor_kind=ActorKind.USER` / `correlation_id=...`.
- `01_configuration_identity_implementation_blueprint.md` §8.5 — Lifecycle SYSTEM construction example updated with `actor='SYSTEM'` / `actor_kind=ActorKind.SCHEDULER` / deterministic `request_id` / `correlation_id` (`system:<job-name>:<run-id>`).
- `01_configuration_identity_implementation_blueprint.md` §8.7 — Database audit-context propagation rewritten: `audit_ctx: AuditContext` parameter; Application Service derives via `AuditContext.from_identity(identity_ctx, operation=...)`; field references updated to `audit_ctx.actor` / `audit_ctx.actor_kind` / `audit_ctx.ip` / `audit_ctx.scope` / `audit_ctx.correlation_id` / `audit_ctx.request_id`.
- `01_configuration_identity_implementation_blueprint.md` §8.13 — acceptance tests extended for renamed + new fields.
- `01_configuration_identity_implementation_blueprint.md` §8a (NEW) — full AuditContext blueprint: §8a.1 fields, §8a.2 immutability, §8a.3 validation, §8a.4 canonical construction (`AuditContext.from_identity(...)`), §8a.5 forbidden constructor paths (verbatim from Database §12.1.8), §8a.6 Database explicit-parameter receipt + fail-close, §8a.7 ContextVar discipline, §8a.8 acceptance tests including BL purity invariant.

**Cross-layer impact**:
- **Configuration & Identity**: typed contracts canonical-aligned with Database §12.1.8.
- **Database**: no Database future edits needed in Batch 7 — Database Blueprint §6.5 + §12.1.8 already reference the canonical shape; Batch 7 closes the Configuration side that Database was already calling.
- **Services & Jobs**: Application Services that previously used `AuditContext.from_communication_context()` need to migrate to `AuditContext.from_identity(identity_ctx, operation=...)`; tracked as out-of-scope follow-up (Services & Jobs future not in allowed-files list per Batch 7 instructions).
- **Communication**: Communication middleware that previously constructed `IdentityContext(user=...)` needs to migrate to `IdentityContext(actor=..., actor_kind=ActorKind.USER, ...)`; tracked as out-of-scope follow-up (Communication future not in allowed-files list).
- **Lifecycle**: Lifecycle SYSTEM-identity construction now has canonical example in §8.5; tracked as out-of-scope follow-up for Lifecycle future to mirror.
- **Business Logic**: zero impact — BL is pure-deterministic and never sees IdentityContext / AuditContext (per Cross-Cutting §19); Batch 7 §8a.8 acceptance test makes this CI-checkable.
- **UI**: no impact — UI receives `IdentityContext`-derived display data via Gateway Protocol; UI does not construct identity for back-end authorization.
- **Logging**: continues to read `correlation_id` ContextVar at log-emit time for log-line enrichment (allowed per §8a.7 / §8.11).
- **Cross-Cutting**: no impact — typed identity / audit contracts live in Configuration & Identity per Manifest §4.12.

**Verification**: grep `actor` + `actor_kind` + `correlation_id` in `06_configuration_and_identity/future/` shows them active in Architecture §6.4 + §7.4 + Blueprint §8.1 + §8a.1. grep `from_communication_context\|from_context_var` shows zero active references — only forbidden-pattern callouts. grep `user: str` (the old field name) shows zero remaining active first-implementation references in §8 — only Resolution Notes / migration shim text.

**Residual risk**: 
1. Services & Jobs Blueprint Application Service code samples that derive `AuditContext` from ContextVars or call `AuditContext.from_communication_context()` need migration to `AuditContext.from_identity(...)`. Tracked as out-of-scope follow-up for a future Services & Jobs batch.
2. Communication Blueprint route middleware that constructs `IdentityContext(user=..., ...)` needs the renamed-field migration. Tracked as out-of-scope follow-up for a future Communication batch.
3. Lifecycle Blueprint SYSTEM-identity construction code paths should mirror Configuration §8.5 example. Tracked as out-of-scope follow-up for a future Lifecycle batch.
None of these residuals invalidate Batch 7 — the canonical contract is now declared.

---

### ReadinessGateConfig Resolution

**Problem**: Batch 3 reconciled Lifecycle ↔ Communication readiness handling (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY` wire codes with state-dependent Retry-After defaults `5` / `30` / `30`). Communication Blueprint §24a.3 already references a typed `ReadinessGateConfig` injected into `ReadinessGateMiddleware` with field names `retry_after_starting_seconds` / `retry_after_stopping_seconds` / `retry_after_not_ready_seconds`. But Configuration & Identity future did not formalize this typed view or register the underlying setting keys. Lifecycle Blueprint §10.8 says "Configuration-tunable per state via `ReadinessGateConfig` per Communication Blueprint §24a.3" — pointing at a Configuration contract that did not exist yet.

**Root cause**: Communication Blueprint §24a.3 + Lifecycle Blueprint §10.8 were authored during Batch 3 with the typed view named and Communication consuming it; the Configuration side was deferred (per Batch 3 audit residual #2). Batch 7 closes that follow-up.

**Options considered**:
1. Formalize `ReadinessGateConfig` in Configuration with the field names + defaults Communication / Lifecycle already reference. **Chosen.** Single source of truth = Configuration; Communication consumes via DI; Lifecycle does not hold parallel values; Configuration does NOT own readiness state.
2. Embed the constants in Communication directly (skip Configuration). **Rejected** — operators cannot tune Retry-After without code change; violates the principle that operational tunables flow through Configuration; conflicts with Communication Blueprint §24a.3 which already explicitly types the config view.
3. Move the constants to Lifecycle. **Rejected** — Lifecycle owns readiness *state*, not *tunable values*; mixing tunable values with state would create a second source of truth.

**Chosen decision**: Configuration Architecture §7.1 + §7.2 declare `ReadinessGateConfig` as a `ConfigProvider` typed output + register the three `readiness.*` setting keys; Configuration Blueprint §11a (NEW) declares the full typed view with §11a.1 purpose, §11a.2 fields (verbatim Communication Blueprint §24a.3 names), §11a.3 validation, §11a.4 defaults source of truth, §11a.5 construction, §11a.6 consumer pattern, §11a.7 ownership boundary table, §11a.8 forbidden-outcomes list, §11a.9 acceptance tests; Configuration Blueprint §5.10.2 (NEW) registers the three SettingDefinition entries with type / default / range / validators / ownership / ui_visibility / audit_policy / description.

**Why this decision**: (a) closes Batch 3 follow-up; (b) makes Configuration the single source of truth for tunable Retry-After values; (c) preserves Lifecycle as readiness-state owner; (d) preserves Communication as route-enforcement + 503-envelope owner; (e) defaults `5` / `30` / `30` match Batch 3 reconciliation verbatim; (f) operator can tune without code change.

**Files / sections changed**:
- `00_configuration_identity_future_architecture.md` §7.1 — `ConfigProvider` typed outputs extended with `ReadinessGateConfig` (3 fields with default values + validation rules); ownership note clarifying Configuration owns values, Lifecycle owns state, Communication owns route enforcement.
- `00_configuration_identity_future_architecture.md` §7.2 — SettingsDefinitionRegistry "Required first-implementation registry coverage" subsection enumerates `readiness.retry_after_starting_seconds` (`5`), `readiness.retry_after_stopping_seconds` (`30`), `readiness.retry_after_not_ready_seconds` (`30`) with full type / range / ownership / `is_secret` / `requires_restart` / `audit_policy` per setting.
- `01_configuration_identity_implementation_blueprint.md` §5.10.2 — full SettingDefinition entries for the three readiness retry-after keys with `range=ge:1, le:300|600` (zero forbidden, bounded maximum), validators, ownership, ui_visibility, audit_policy, description.
- `01_configuration_identity_implementation_blueprint.md` §11a (NEW) — full ReadinessGateConfig blueprint covering purpose / fields / validation / defaults source of truth / construction / consumer pattern / ownership boundary table / forbidden outcomes / acceptance tests.

**Cross-layer impact**:
- **Configuration & Identity**: typed view + Registry entries declared.
- **Communication**: `ReadinessGateMiddleware` per Communication Blueprint §24a.3 already consumes `ReadinessGateConfig` via DI — no Communication future edits needed in Batch 7. The middleware's pseudocode in Communication §24a.3 references `self._config.retry_after_starting_seconds` / `self._config.retry_after_stopping_seconds` / `self._config.retry_after_not_ready_seconds` and Configuration §11a.2 uses the same field names verbatim.
- **Lifecycle**: Lifecycle Blueprint §10.8 already cross-references "Configuration-tunable per state via `ReadinessGateConfig`" — Configuration now provides that contract. Lifecycle does NOT hold parallel retry-after values (CI grep static check in §11a.9). No Lifecycle future edits needed in Batch 7.
- **Database / Services & Jobs / UI / BL / Logging / Cross-Cutting**: no impact.

**Verification**: grep `ReadinessGateConfig` in `06_configuration_and_identity/future/` shows it active in Architecture §7.1 + §7.2 + Blueprint §5.10.2 + §11a. grep `retry_after_starting_seconds\|retry_after_stopping_seconds\|retry_after_not_ready_seconds` confirms canonical field names + defaults `5` / `30` / `30`. grep `readiness\.retry_after_` confirms canonical Registry key namespace (no `lifecycle.retry_after_*` / `communication.retry_after_*` parallel namespaces).

**Residual risk**: 
1. None for the typed view itself.
2. If Lifecycle Blueprint or Communication Blueprint inadvertently introduce parallel retry-after values in a future batch, the §11a.9 CI grep static check is the regression guard.
3. Operator-runbook documentation for tuning the three values is operations concern, not Configuration future scope.

---

**End of Batch 7 Configuration & Identity Follow-up Resolution Notes.**
