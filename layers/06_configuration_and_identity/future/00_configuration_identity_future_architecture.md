# 00 — Configuration & Identity Future Architecture

> **هذا الملف = future architecture للطبقة Configuration & Identity. ليس implementation. ليس settings UI design. ليس secrets migration script. ليس Database design.**
>
> القَرارات strong مع justification من `current/` evidence. الـ guarantees تَنتَقِل، الـ implementations مَفتوحَة.

---

## 1. Purpose

`current/` يَكشِف 11 ملف يَخدِم 6 أَنواع config (process-wide، per-PC، DB-backed، schema constants، secrets، identity state) + 4 أَنواع shared/touched-by (path_safety، messages، startup_manager، settings_db). الـ ownership غير-مَحسومَة في 6 من 17 cross-layer guarantee.

هذا الملف يُحَدِّد:
- ما تَملِك Configuration & Identity في future (storage-agnostic).
- ما لا تَملِكه (للحَدّ من scope creep).
- الـ contracts التي تُقَدِّمها للطبقات الأخرى.
- الـ technology direction (typed config، storage split، secrets، context).
- الـ failure behavior (fail-closed defaults).
- الـ acceptance criteria.

**لا يَكتُب هنا**:
- Python code أو schema migrations.
- Pydantic / dataclass definitions تَفصيلية.
- secrets migration tooling.
- settings UI design.

**يَلتَزِم بـ**:
- `00_FUTURE_OWNERSHIP_MANIFEST.md` (single-owner rule + 18 ownership decisions في §4 — خاصَّة §4.4 secret_store، §4.5 settings_db، §4.7 messages، §4.8 startup_manager، §4.12 app_state).
- `00_FUTURE_ARCHITECTURE_RULES.md` (5 أَقسام إِلزامية، dependency direction، forbidden direct calls، no hidden globals).
- `00_INITIAL_LAYER_MAP.md` (Configuration & Identity = settings + secrets + role، Closed by Default).
- `02_database/future/00_database_future_architecture.md` (DatabaseConfig injection، no Database → app_config).
- `02_database/future/01_database_implementation_blueprint.md` (Configuration injects via `DatabaseConfig` parameter).

---

## 2. Current Lessons

### 2.1 Current config sources + fragmentation

من `current/19 §0.5` + `00_index`:

| نَوع | الملف | المُلكية الحالية | المُشكِلَة |
|------|-------|--------------------|-----------|
| Process-wide config | `app_config.py` (645 سطر) — JSON file | Identity | single-file، schema versioning manual، DEFAULTS مَكتوبة في code |
| Per-PC config | `local_settings.py` (134 سطر) — JSON file | Identity | per-machine boundary صَريحَة، good pattern |
| DB-backed settings | `settings_db.py` (684 سطر) — SQLite table | shared (Identity defines + Database stores) | ME-3 manual sync drift risk |
| Schema constants | `setting_keys.py` (206 سطر) — StrEnum + DEFAULTS | Identity | source of truth للـ keys، لكن drift مع DB |
| Secrets | `secret_store.py` (662 سطر) — DPAPI/Fernet/plaintext | shared (Identity ↔ Communication) | 3-tier complex، plaintext fallback، ownership غير-مَحسومَة |
| Identity state | `app_state.py` (364 سطر) — ContextVars + globals | Identity | 4 concerns مَخلوطَة (scope + import slot + pause + active scope) |
| Path foundation | `helpers.py` (187 سطر) + `files_root.py` (96 سطر) | Identity | BASE_DIR computed at import — lifecycle assumption |
| Auto-startup | `startup_manager.py` (212 سطر) — winreg | shared (Identity ↔ Lifecycle) | Windows-only، preference vs implementation mixed |
| Path safety | `path_safety.py` (194 سطر) | cross-cutting (File Safety) | Identity touched-by فقط، not owner |
| Error catalog | `messages.py` (95 سطر) — Arabic strings | UI / i18n | Identity touched-by، not owner |

### 2.2 Settings meaning vs settings storage

**Current state**:
- `setting_keys.py` يَحوي keys + DEFAULTS + range constraints (= meaning).
- `settings_db.py` يَحوي SQLite storage + cache + generation counter (= storage).
- ME-3 = manual sync between two — drift risk، documented as KNOWN LIMITATION.
- post-write hook (HI-2) keeps cache consistent post-commit.

**Lesson**: split Owner already exists conceptually but enforced manually. Future = formalize via contract.

### 2.3 secret_store behavior (3-tier)

من قراءة فعلية للـ summary §1.2:
- **Tier 1**: DPAPI (Windows) + per-install entropy (F-27) + cache integrity SHA-256 (F-027).
- **Tier 2**: Fernet (AES-128-CBC + HMAC-SHA256) + scrypt KDF (fallback for non-Windows أو missing pywin32).
- **Tier 3**: plaintext + WARNING log (last-resort fallback).
- self-describing prefixes: `dpapi:`، `fernet:` (no prefix = plaintext).
- F-004 entropy lock invariant — **CRITICAL** (DO NOT loosen، tripwire-protected).
- legacy DPAPI envelope compat (pre-F-27 envelopes still decryptable).
- SS-01 LOCAL_MACHINE scope (any local user reads if reads app_config.json) — F-27 entropy + LOCALAPPDATA ACL mitigation.

**Lesson**: tier model preserves working fallback، لكن Tier 3 plaintext WARNING-only = security gap في production. future = no plaintext downgrade لو required secret.

### 2.4 Local vs shared settings boundary

**Current**:
- local_settings.json: theme، START_ON_BOOT، notifications_enabled_on_this_pc، sentry_user_salt.
- app_config.json: role، token، paths، server endpoint، TLS config، tuning (mixed local + shared).
- settings_db (SQLite): DB-backed shared settings (thresholds، system flags، ACTIVE_SCOPE).

**Lesson**: 3-store mix works، لكن boundary بين app_config (process-wide) و settings_db (DB-backed) ضَبابي. future = sharper local/shared/per-user/per-scope boundaries.

### 2.5 app_state / ContextVars

**Current state** (4 concerns mixed):
- **R7-1 ContextVar `_current_scope_cv`**: per-request scope from RPC middleware.
- **`_active_scope` global**: UI singleton للـ standalone/server local UI.
- **import slot context manager** (F-04): single-import enforcement.
- **pause notifications counter** (Batch 07 / Snake.md 6.13): multi-window pause coordination.
- F-12 ContextVar replaces freeze/unfreeze (R6-6 dead code removed).
- F-17 RLock re-entrant for callbacks.

**Lesson**: 4 concerns في ملف واحد = scope confusion. Manifest §4.12 already proposed split. future = explicit context object passed through contracts، ContextVars limited to Communication boundary adapter.

### 2.6 Role determination (standalone/server/client)

**Current state**:
- 3-role schema: `standalone` / `server` / `client` (R4-13 enum).
- `_REQUIRED_BY_ROLE` dict: required fields per role.
- `_PATH_FIELDS_BY_ROLE` dict: path validation per role.
- adding role = code change.
- role determined من config file على boot.
- F-002 fail-closed validation: malformed target / missing fields / empty paths → ConfigError.

**Lesson**: 3-role enum works لكن hardcoded. future = declarative role schema، first-class server/client، standalone may become dev-only.

### 2.7 First-run setup

**Current state**:
- first-run wizard (UI) determines role + writes app_config.json.
- MAIN-11 late-wizard restart workaround للـ sys.modules monkey-patch issue.
- MAIN-12 honor wizard cancel → clean exit.
- token generated by wizard، encrypted by secret_store.

**Lesson**: first-run is multi-layer flow (UI orchestrates، Identity owns policy، Communication generates token). late-wizard restart = anti-pattern (Manifest §4 + Lifecycle anti-pattern). future = first-run safe initialization without restart workaround.

### 2.8 startup_manager

**Current state** (shared with Lifecycle):
- HKCU\Run Registry entry (Windows-only).
- frozen-only execution (skip dev mode).
- MAIN-11 always-quote startup path.
- path mismatch detection (case-insensitive).
- `_is_frozen` check.

**Lesson**: preference (هل auto-start؟) = Identity. implementation (Registry write) = Lifecycle/Operations. Manifest §4.8 already proposed split.

### 2.9 path_safety

**Current state** (cross-cutting):
- PATH-01 collapse + UNC normalize.
- M6 NFC normalization.
- Windows reserved name blocking (CON، PRN، AUX، NUL، COM1-9، LPT1-9).
- ADS / control chars rejection.
- length cap (200 chars).
- documented non-defense (symlinked root + operator ACL).

**Lesson**: Identity touched-by، ownership = Shared Foundation / File Safety (Manifest §4.6).

### 2.10 messages

**Current state** (UI / Error Reporting):
- Arabic strings catalog.
- graceful fallback (missing key → returns key).
- self-describing exception types.

**Lesson**: Identity consumes (raises ConfigError مع code، UI translates)، لكن مَلكية = UI / i18n (Manifest §4.7).

### 2.11 Settings cache + generation

**Current state**:
- DB-02 settings cache + generation counter.
- post-write hook (HI-2) synchronous post-commit.
- generation guard (M-01) لـ stale-detection.
- في write_lock invalidation (Issue 006).

**Lesson**: pattern strong، تَنتَقِل سُلوكياً. implementation (in-process cache + generation int) مَفتوحَة.

### 2.12 Token handling

**Current state**:
- token in app_config.json (encrypted via secret_store).
- per-client registry (additional_tokens list) — error.md #33.
- token_id + token_value tuples.
- legacy single-token compat (id="legacy").
- F-14 cache clear on rotation.
- MAIN-14 plaintext validation post-decrypt (≥ 32 chars).
- SRV-10 token preservation across DPAPI identity changes.

**Lesson**: token storage = Identity. token verification = Communication. split clear، لكن currently coupled via app_config import.

### 2.13 Strengths to preserve

من `19 §1` + `17 strengths`:
- atomic write pattern (tmp + os.replace + retry).
- atomic update under single lock (F-29).
- 3-tier secret store with self-describing prefixes.
- per-install entropy (256-bit equivalent، F-27).
- cache integrity check (F-027).
- ContextVar-based per-request scope isolation.
- generation counter للـ stale detection.
- post-write hook synchronous.
- fail-closed validation (CFG-01).
- centralized thresholds (ME-3).
- self-describing exception types.
- "no project imports" pattern في foundation modules.

### 2.14 Weaknesses to remove

من `19 §3` + `18 weaknesses`:
- ME-3 manual sync (drift risk).
- Tier 3 plaintext fallback (security gap).
- secret_store ↔ app_config tight coupling.
- 4 concerns mixed in app_state.
- Hardcoded `_REQUIRED_BY_ROLE` / `_PATH_FIELDS_BY_ROLE` (adding role = code change).
- Hardcoded subdirectory names (`'data'`، `'backups'`، `'case_files'`، `'_staging'`).
- 19 module-level globals total.
- Hardcoded thresholds (10+).
- No schema versioning (only APP_VERSION للـ RPC negotiation).
- Windows-only primitives (DPAPI، winreg، LOCALAPPDATA env).
- No type-safety on config values (raw dict access).
- No automated full Configuration boot flow tests.
- Single-file JSON storage = adding optional fields = code change.

### 2.15 Historical bugs to remember

من preservation summary:
- **CFG-SEC-01** (renamed from legacy `F-008`) Sentry user salt per-install entropy invariant: 256-bit per-install salt MUST replace any public-literal default; the original audit fix must NOT regress. Per Manifest §8 marker namespace (Batch 13 / F-026 reconciliation).
- **F-29** atomic update_atomic (concurrent writes corrupted config).
- **F-002** fail-closed validation (silent fallback to standalone).
- **F-26** tls_required default True (no silent HTTP downgrade).
- **MAIN-14** plaintext token validation.
- **F-004** entropy lock invariant (CRITICAL — DO NOT loosen).
- **CFG-01** atomic encrypt failure raises (no plaintext fallback for required secret).
- **R7-1** ContextVar per-request scope (F-003 fail-closed).

---

## 3. Future Responsibility (ما تَملِك Configuration & Identity)

من `00_INITIAL_LAYER_MAP.md §6`:
> "Configuration & Identity — تحفظ إعدادات التطبيق، تدير الأسرار، وتحدد الدور (standalone/server/client)."

### 3.1 ما تَملِك في future:

1. **Configuration schema** — declarative definition لكل setting (key + type + default + range + ownership).
2. **Setting keys + meaning** — single source of truth للـ namespace.
3. **Defaults** — exclusively defined here، not duplicated في DB schema أو code.
4. **Validation rules** — type + range + format + cross-field constraints.
5. **Allowed ranges** — declared في schema، enforced at boundary (load + write).
6. **Environment / profile selection** — dev / staging / production (extensible).
7. **Role identity** — standalone / server / client (or future equivalent — see §6.5).
8. **Server URL / database connection config as typed `DatabaseConfig`** — produced for Database injection.
9. **Communication config as typed `CommunicationConfig`** — produced for Communication injection.
10. **Secrets and credentials ownership** — tokens، DB passwords، TLS certificate paths.
11. **Token storage and rotation policy** — secret_store contract + rotation lifecycle.
12. **Active / current scope identity** — per-process active scope + per-request scope contract.
13. **Current user / current IP context contract** — explicit context object propagated through contracts.
14. **Local-machine settings vs shared/server settings boundary** — strict policy.
15. **Startup preference meaning** — "should app auto-start؟" = Identity decision (implementation = Lifecycle).
16. **Security-sensitive configuration policy** — `tls_required`، `error_reporting_enabled`، `notifications_enabled_on_this_pc`.
17. **Config versioning + migration policy** — schema_version + forward-only migrations + backup-before-migrate.
18. **Config validation and fail-closed behavior** — invalid config = boot abort with explicit message.

### 3.2 Configuration & Identity يَملِك الـ contract، ليس كل callsite

Configuration & Identity يَملِك:
- **Schema definition** (what settings exist).
- **Validation policy** (what values valid).
- **Failure behavior** (fail-closed، fail-loud).
- **Ownership boundary** (what's local، what's shared، what's secret).

Configuration & Identity **لا يَلزَم** أن يَكتُب كل storage backend. Database may store DB-backed settings (per Manifest §4.5). OS credential store may hold secrets. Local file may hold per-machine config. كل storage backend يَخدِم contract من Configuration & Identity.

---

## 4. Out of Scope (ما لا تَفعَل Configuration & Identity)

### 4.1 لا تَملِك (مُؤَكَّد من Manifest + current evidence):

- ❌ **Database storage implementation** — Manifest §4.5 split: Configuration owns meaning، Database owns storage adapter.
- ❌ **Database transactions** — Database (per `02_database/future`).
- ❌ **Settings persistence mechanics beyond storage contract** — Configuration یُعَرِّف schema، Database/file/OS-store يُنَفِّذ persistence.
- ❌ **UI rendering of settings** — UI (settings dialog، first-run wizard presentation).
- ❌ **Communication transport** — Communication owns RPC، TLS، pairing.
- ❌ **Authentication route implementation** — Communication (rpc_app `_check_auth`).
- ❌ **Business Logic decisions** — Business Logic (validation rules تَعتَمِد على schema، لكن semantic decisions = BL).
- ❌ **File-system operations beyond path validation policy** — Services & Jobs / file_manager. path_safety is shared primitive، not Identity-owned.
- ❌ **Audit storage** — Database (Manifest §4.1).
- ❌ **Audit / forensics semantics** unless tied to identity context — Logging & Diagnostics (Manifest §4.1).
- ❌ **Lifecycle boot/shutdown orchestration** — Lifecycle owns sequencing، Configuration provides values to inject.
- ❌ **OS credential store implementation** — Security primitive / OS-level. Configuration consumes via SecretProvider contract.
- ❌ **Auto-startup Registry write** — Lifecycle / Operations executes (Manifest §4.8). Configuration owns "should auto-start" preference.

### 4.2 Cross-layer touchpoints — Configuration provides، doesn't execute:

- **DatabaseConfig**: Configuration produces، Lifecycle injects، Database consumes — Database does NOT import `app_config`.
- **CommunicationConfig**: Configuration produces، Lifecycle injects، Communication consumes — Communication does NOT own secret storage.
- **SettingsPolicy**: Configuration produces، Services/UI consume via contract.
- **IdentityContext** (user، ip، scope): Communication populates per-request، Database/Services consume via parameter.
- **StartupPreference**: Configuration stores، Lifecycle reads + applies.

---

## 5. Ownership Decisions

> **هذا الجَدول يَحسِم 20 ownership question من `current/` + Manifest. كل entry: Owner + Consumers + ما لا يُنقَل + Future contract + Risk + Acceptance.**

| # | Concern | Owner in future | Consumers | What current did | Future decision | Risk | Acceptance criteria |
|---|---------|------------------|-----------|------------------|------------------|------|---------------------|
| 1 | **app_config (process-wide config)** | Configuration & Identity | Database (DatabaseConfig)، Communication (CommunicationConfig)، Lifecycle (StartupPreference) | single JSON file، DEFAULTS in code، tight coupling مع secret_store | typed `ConfigProvider` produces typed config objects per consumer. JSON file may remain storage backend (or replaced)، but consumers see typed objects only. لا direct `app_config.get(key)` API. | breaking change for consumers — must use new injection contracts | (a) Database boot test: `database.initialize(DatabaseConfig)` works without importing app_config. (b) static check: لا `from utils import app_config` في Database/Communication. |
| 2 | **local_settings (per-PC config)** | Configuration & Identity | UI (theme، startup preference)، Logging (Sentry user salt per-install entropy — `CFG-SEC-01` (renamed from legacy `F-008` per Batch 13 / F-026 marker namespace cleanup)) | atomic write (`CFG-LS-01` invariant)، per-machine، separate file | retained as **per-machine local store**. typed `LocalMachineConfig` object exposed. atomic write contract preserved (`CFG-LS-01`). | per-PC ↔ shared boundary requires discipline (UI must not leak shared settings into local) | (a) static check: shared settings cannot be written to local store via API. (b) audit: contract methods enforce target store at type level. |
| 3 | **settings_db (DB-backed shared settings)** | **Split** (Manifest §4.5): <br>• Configuration owns schema/keys/defaults/ranges. <br>• Database owns storage adapter (per `02_database/future`). | Business Logic (thresholds)، Services (auto-backup، cleanup)، UI (settings dialog) | ME-3 manual sync drift | `SettingsDefinitionRegistry` (Configuration) + `SettingsStorageRepository` (Database). single source of truth = Registry. Storage validates against Registry on write. | drift between Registry + Storage if not enforced | (a) Storage rejects keys not in Registry. (b) Defaults read from Registry، not duplicated in Storage. (c) ME-3 manual sync eliminated — Registry = single source. |
| 4 | **setting_keys** | Configuration & Identity (becomes `SettingsDefinitionRegistry`) | All settings consumers | StrEnum + DEFAULTS + range comments | typed `SettingDefinition` objects: `(key، type، default، min، max، ownership='local'|'shared'|'secret'، requires_restart=bool)`. Registry exposes lookup by key. | adding setting requires Registry entry — but this is intended | (a) Adding setting = single Registry change، automated alignment with Storage. (b) لا duplicated DEFAULTS انywhere. |
| 5 | **secret_store** | **Configuration & Identity (with SecretProvider contract)** — Manifest §4.4. **NOT Communication**. | Communication (consumes token verification)، Lifecycle (boot reads/writes secrets)، Logging (consumes per-install salt) | DPAPI/Fernet/plaintext 3-tier، shared ownership ambiguous | `SecretProvider` contract owned by Configuration & Identity. backend choice (OS credential store vs encrypted file vs hybrid) = §6.3 decision. Communication consumes via `SecretProvider.get(key)` — لا direct file/registry access. **Required secrets** fail-closed لو unavailable. **Plaintext downgrade forbidden** for required secrets. | Tier 3 plaintext fallback removed = some dev environments may break | (a) static check: لا direct file/registry access for secrets outside SecretProvider. (b) integration test: required secret missing → boot aborts loud. (c) لا plaintext fallback for tokens/passwords. |
| 6 | **app_state** | **Split** (Manifest §4.12 — formalized): <br>• `IdentityContext` (scope + user + ip): Configuration & Identity. <br>• Import slot: Services & Jobs. <br>• Pause notifications counter: UI / Notification ownership. <br>• Per-request ContextVar boundary adapter: Communication. | varies per concern | 4 concerns mixed in single file، 19 globals | split into 4 separate modules/concerns. Configuration owns IdentityContext shape + active scope persistence. Communication populates per-request ContextVars at middleware boundary. Repositories receive `IdentityContext` via explicit parameter. | refactor scope wide — many call sites | (a) IdentityContext passed explicitly to Repository methods (per `02_database/future` §6.5). (b) ContextVars only in Communication boundary code. (c) لا cross-concern globals. |
| 7 | **active/current scope** | Configuration & Identity | UI (display)، Database (per-request via IdentityContext)، Services (cycle scope) | UI singleton + RPC ContextVar + settings_db row | declarative: <br>• **active scope** = persistent setting (per-machine for standalone، per-server for server). stored via Storage Repository، schema in Registry. <br>• **current scope** = per-request value in IdentityContext، populated by Communication middleware OR explicit caller. <br>• fail-closed لو missing / ambiguous (no silent default). | client must always send X-Caller-Scope header | (a) RPC without X-Caller-Scope → 400 Bad Request (already current behavior — F-003). (b) cross-scope read attempt → fail-closed. (c) wildcard scope refused unless explicit caller. |
| 8 | **current actor / current IP** (renamed from "current user / current IP" per Batch 7 — see §6.4 canonical) | Configuration & Identity (defines `IdentityContext` + `AuditContext` shape per §6.4 + §7.4 — Batch 7 canonical) | Communication constructs explicit `IdentityContext` at request boundary (per §6.4.3)، Database consumes explicit `AuditContext` (audit per `02_database/future` §6.5 + §12.1.8)، Services consume `IdentityContext` (logging + audit derivation) | ContextVars set from RPC middleware، history_db reads via .get() (current behavior — replaced under future) | Canonical `IdentityContext` shape per §6.4.1: `actor: str`، `actor_kind: ActorKind`، `scope: str`، `ip: str \| None`، `request_id: str`، `correlation_id: str`، `role: Role`، `token_id: str \| None`، `source: IdentitySource \| None`. Canonical `AuditContext` subset per §6.4.2: `actor`، `actor_kind`، `ip`، `scope`، `correlation_id`، `request_id` — derived via `AuditContext.from_identity(identity_ctx، operation=...)` (the only allowed constructor; `from_communication_context()` / `from_context_var()` are FORBIDDEN per Database §12.1.8 + RCG-003 / F-013). Communication middleware constructs `IdentityContext` from request headers + boundary policy. Repositories receive `audit_ctx: AuditContext` as explicit parameter. لا ContextVar.get() inside Repository / Service / BL / UI code (per §6.4.4). | refactor cost | (a) audit row writes always include explicit `AuditContext` (per `02_database/future` §6.5 + §12.1.8). (b) لا `current_user.get()` in Repository / Service / BL / UI code (CI grep — per §6.4.4). (c) `IdentityContext` and `AuditContext` immutable after construction. (d) `actor` is the canonical IdentityContext field name (renamed from prior `user` per Batch 7 / Database §12.1.8 audit alignment). |
| 9 | **server / client / standalone role** | Configuration & Identity | All layers consume role-aware behavior | hardcoded `_REQUIRED_BY_ROLE` + `_PATH_FIELDS_BY_ROLE` dicts، 3-role enum | declarative `RoleProfile` objects in Registry. each role declares: required fields، path policy، secret requirements، startup behavior. adding role = single Registry entry، not code change. **standalone may become dev-only mode** — see §6.5. | role enum extension breaks consumers | (a) adding role = Registry change only. (b) role-aware behavior driven by RoleProfile metadata، not hardcoded `if role == 'X'`. |
| 10 | **server URL / connection profile** | Configuration & Identity | Communication client mode | `app_config.json` field | typed `ConnectionProfile(host، port، tls_required، fingerprint?)`. Communication consumes via injection. | TLS fingerprint pinning policy must remain (F-26 + error.md #34) | (a) `tls_required=True` default (F-26 preserved). (b) plaintext refused on non-loopback unless explicit. |
| 11 | **database credentials / DatabaseConfig** | Configuration & Identity | Database (per `02_database/future` §6) | DB credentials في app_config (mixed plaintext/encrypted) | `DatabaseConfig(host، port، database، user، password_secret_key، pool_size، timeouts)`. password retrieved via SecretProvider on construction. injected to Database at initialize. **Database does NOT import app_config or settings_db**. | secret retrieval must succeed at boot — fail-closed | (a) Database boot test: `database.initialize(DatabaseConfig)` succeeds with valid config. (b) missing DB password → boot aborts loud. (c) static check: لا `from utils import app_config` في Database modules. |
| 12 | **auth token / pairing token** | Configuration & Identity (storage) + Communication (verification) | Communication (rpc_app `_check_auth`) | per-client registry `additional_tokens` list | `TokenRegistry` exposed via SecretProvider. Communication consumes for `_check_auth`. Token rotation = Configuration responsibility (rotate API). Communication clears cache on rotation event (F-14 preserved). | rotation breaking active clients | (a) rotate API atomic (F-14 preserved). (b) old token invalidated immediately. (c) Communication subscribes to rotation event (لا polling). |
| 13 | **startup_manager** | **Split** (Manifest §4.8): <br>• preference (auto-start yes/no) = Configuration & Identity. <br>• OS-level Registry write = **Lifecycle / Operations**. | UI toggles preference، Lifecycle reads + applies | mixed (preference + Registry op في same module) | Configuration stores preference as setting. Lifecycle reads on boot، applies to Registry if frozen. preference and OS implementation decoupled. | Windows-only Registry implementation tied to deployment | (a) preference change ≠ Registry write at preference-change-time. (b) Registry write happens only at boot or explicit Lifecycle action. (c) static check: Configuration modules don't import winreg. |
| 14 | **path_safety** | **Shared Foundation / File Safety (Horizontal)** — Manifest §4.6. **NOT Identity-owned**. | Services (file_manager، upload_staging، import)، Configuration (path validation in app_config), UI (path display) | utils/path_safety.py — Identity touched-by | path safety primitives = standalone module under Shared Foundation category. Configuration consumes for path validation in config schema. **NOT Configuration-owned**. | placement decision (where does Shared Foundation live structurally) deferred to Manifest §3.2 | (a) path_safety module independent of Configuration imports. (b) Configuration uses path_safety for validation، doesn't own primitives. |
| 15 | **messages** | **UI / i18n (Horizontal)** — Manifest §4.7. **NOT Identity-owned**. | UI (display errors)، Configuration (raises ConfigError مع code) | utils/messages.py — Identity touched-by | error catalog = UI / i18n responsibility. Configuration raises typed exceptions with code; UI translates to user-facing string via catalog. **NOT Configuration-owned**. | i18n framework choice deferred | (a) Configuration raises typed exceptions، not pre-formatted strings. (b) UI consumes catalog، Configuration doesn't import messages module. |
| 16 | **first-run setup** | **Multi-owner**: <br>• policy (what's required per role) = Configuration & Identity. <br>• flow orchestration (UI wizard) = UI. <br>• token generation = Communication / Security primitive. <br>• Lifecycle handles boot transition. | varies | late-wizard restart workaround (MAIN-11 anti-pattern) | first-run runs without restart workaround. Configuration provides typed schema for required fields per role. UI presents wizard. Communication generates token. Lifecycle transitions cleanly without sys.modules monkey-patch. | Lifecycle redesign required (out of Configuration scope) | (a) first-run completes without app restart. (b) لا `_RemoteModule` sys.modules mutation. (c) configuration validation runs after wizard completion، before app fully starts. |
| 17 | **config generation / cache invalidation** | Configuration & Identity (semantics) + Database (storage adapter exposes generation counter) | All cache consumers | DB-02 in-process cache + post-write hook | generation counter exposed via Storage contract. consumers compare snapshot vs current. post-write hook fires synchronously after commit. event_bus secondary channel. | stale cache bugs | (a) generation increments atomically with write. (b) post-write hook synchronous. (c) acceptance test: cache miss after write within same process. |
| 18 | **settings defaults and validation ranges** | Configuration & Identity (Registry) | All settings consumers | DEFAULTS scattered: setting_keys + DB CHECK + UI form validation | single Registry entry per setting includes default + range. consumers query Registry, لا duplicate DEFAULTS. | adding setting = Registry change | (a) static check: لا hardcoded defaults outside Registry. (b) DB CHECK constraints generated from Registry definitions during migration. |
| 19 | **environment-specific config** | Configuration & Identity | Lifecycle (boot loads correct profile) | `TRADEM_ENV` env var (production / development) — used by Sentry init | typed `Environment` enum. Configuration loads profile-specific defaults overlaid on base schema. لا hardcoded `os.environ.get('TRADEM_ENV', ...)` outside Configuration. | env var-driven configuration anti-pattern (Manifest §6 + Architecture Rules §8) | (a) env vars accessed only في Configuration loader. (b) other modules consume `Environment` enum or specific profile values via injection. |
| 20 | **config migration / versioning** | Configuration & Identity | Lifecycle (boot triggers migration check) | only APP_VERSION (RPC negotiation), no config schema versioning | `config_schema_version` field. forward-only migrations. backup-before-migrate. failure → boot abort. | adding migrations cost | (a) version change requires migration. (b) failed migration leaves config at pre-state (backup-restored). (c) version mismatch at boot → loud abort. |

---

## 6. Technology / Representation Decisions

### 6.1 Typed configuration model

**Decision**: **Typed configuration schema with validation** — typed objects produced by `ConfigProvider` and consumed via injection.

**ليس**: ad-hoc dict access. ليس env-var-only. ليس Pydantic-mandatory (specific framework choice deferred).

**Why**:
- Current `app_config.get(key، default)` raw dict pattern fails on type drift (e.g. `'true'` string vs `True` bool).
- 19 module-level globals + 19 raw `.get()` patterns = no static guarantee.
- Database/future explicitly requires `DatabaseConfig` typed object (per `02_database/future` §6).
- Communication needs typed `ConnectionProfile`, not raw dict.

**Where defaults live**: `SettingsDefinitionRegistry` — single source.

**Where validation lives**: `SettingsDefinitionRegistry` declares range/type/format. Validation runs at:
- load time (boot): full schema validation against current config.
- write time: per-key validation before persistence.
- read time: type coercion via Registry definition.

**How invalid config fails**:
- Missing required field for current role → `ConfigError` with field name + role.
- Out-of-range value → `ConfigError` with key + range + actual.
- Invalid format → `ConfigError` with key + expected format.
- Boot aborts loud (CFG-01 invariant preserved).

**How settings load**:
1. Configuration loader reads storage backends (file، DB، secret store).
2. Loader constructs typed objects via Registry definitions.
3. Loader injects typed objects into consumers via Lifecycle.

**How settings pass to other layers**:
- Database receives `DatabaseConfig` (per Manifest §8).
- Communication receives `CommunicationConfig`.
- Services receive `ServicesConfig` (or feature-specific subset).
- UI receives `SettingsPolicy` describing settable surface.

**Schema versioning**: `config_schema_version` field. forward-only migrations. backup-before-migrate.

**Framework choice deferred**:
- Pydantic v2: mature، rich validation، some runtime overhead.
- dataclasses + custom validation: lighter، manual validation logic.
- attrs: middle ground.
- **Decision deferred to implementation blueprint** (per Architecture Rules §8.2 — no framework choice without behavioral necessity).

**Acceptance test**:
- [ ] Static check: لا `app_config.get(...)` outside Configuration internal.
- [ ] Type test: `DatabaseConfig` parameter type-checked at Database boundary.
- [ ] Validation test: out-of-range value rejected at load.
- [ ] Boot test: missing required field aborts boot loud.

### 6.2 Config storage format

**Decision**: **Split storage by ownership**:
- **local file** (per-machine boot/profile settings) — JSON acceptable initial، format may evolve.
- **server / database storage** (shared application settings) — Database storage adapter (per Manifest §4.5).
- **OS credential store** (secrets) — see §6.3.

**Strict boundary**: <br>
- local file MUST NOT contain shared settings.
- DB-backed storage MUST NOT contain per-machine settings.
- Registry declares ownership per key (`local` | `shared` | `secret`); writes routed by Registry policy.

**Why**:
- Current local_settings.json works well for per-machine settings.
- Current settings_db works for shared settings — Database/future provides Storage Repository.
- Boundary enforced via Registry metadata، not call-site discipline.

**Format choices**:
- **local file format**: JSON acceptable initial. TOML/YAML alternatives = no compelling evidence to switch.
- **shared storage**: Database storage (key/value with generation counter, per `02_database/future` §7.3).

**Risks**:
- file format change (JSON → TOML) requires migration.
- Mitigation: schema_version + migration tooling.

**Acceptance test**:
- [ ] Static check: writing shared key to local store via API → rejected.
- [ ] Static check: writing per-machine key to DB store via API → rejected.
- [ ] Migration test: schema_version mismatch handled with backup + migration.

### 6.3 Secrets storage

**Decision**: **OS credential store-backed (DPAPI on Windows; equivalent on other OS) + encrypted file fallback for non-OS-store environments + plaintext PROHIBITED for required secrets.**

**Why**:
- Current secret_store 3-tier works — DPAPI + Fernet + plaintext WARNING.
- Tier 3 plaintext fallback = security gap for production.
- F-004 entropy lock, F-27 per-install entropy, F-027 cache integrity preserved as behavioral guarantees.

**Future contract**:
- `SecretProvider` interface hides backend.
- Backend selection: OS credential store first; encrypted file fallback if OS unavailable; **fail-closed لو required secret unavailable** — لا plaintext downgrade.
- "required" vs "optional" secret declared in Registry.

**Windows support**: DPAPI via pywin32 (current pattern preserved as one backend).

**Cross-platform**: Pluggable backend (Linux: libsecret/keyring, macOS: Keychain). Initial implementation may be Windows-only with explicit "non-Windows = no-op + fail-closed for required" behavior. Cross-platform extension deferred (Manifest §7).

**Token / password encryption**:
- Token encrypted via SecretProvider.
- DB password = secret (referenced by `password_secret_key` in DatabaseConfig).
- Self-describing prefixes preserved (`dpapi:`، `fernet:`).
- Per-install entropy preserved (F-27 invariant).
- Cache integrity check preserved (F-027).
- Plaintext token validation post-decrypt preserved (MAIN-14).

**Rotation**:
- `SecretProvider.rotate(key) -> new_value`.
- Old value invalidated atomically.
- Consumers notified via event (Communication subscribes for token rotation cache clear, F-14).

**Recovery if secret store unavailable**:
- Required secret unavailable → boot aborts loud.
- Optional secret unavailable → caller decides (degraded mode acceptable for non-required).

**Fail-closed vs degraded mode**:
- Required secret = fail-closed (no operation possible).
- Optional secret = degraded (e.g., Sentry skipped, logged).

**No silent plaintext downgrade**:
- لا fallback path writes plaintext to file when OS store unavailable.
- لا migration path silently re-writes encrypted secret as plaintext.
- Tier 3 plaintext WARNING removed for required secrets.

**Risks**:
- Operator deployment without OS credential store + required secret → boot fails. Mitigation: clear error message + explicit setup runbook.
- Cross-platform secret backend complexity. Mitigation: deferred to platform extension phase.

**Acceptance test**:
- [ ] Required secret unavailable → boot aborts with explicit message.
- [ ] لا plaintext file written for token/DB password.
- [ ] Static check: لا `'plaintext'` mode for required secrets in code.
- [ ] Rotation atomic + old value invalidated.

### 6.4 Identity / context representation (canonical — RESOLVED by Batch 7 / Batch 2 follow-up)

**Decision**: **Configuration & Identity owns the typed `IdentityContext` AND the typed `AuditContext` dataclasses + identity / scope semantics + lifecycle.** Both contexts are passed explicitly through Application Service / Repository contracts. **ContextVars are NOT a future authority** for Database / Services / BL / UI; they are limited to Communication boundary adapters and Logging-correlation enrichment only.

**ليس**: module-level globals. ليس ContextVars throughout codebase. ليس hybrid where ContextVar.get() called inside Repository / Service / BL / UI. ليس "AuditContext derived from a ContextVar" — that wording is REMOVED.

**Why**:
- Current ContextVars (R7-1، R4-8) work but invisible at Repository signature level.
- Database/future explicitly requires `audit_ctx: AuditContext` parameter (per `02_database/future` §6.5 + §12.1.8 + RCG-003 / F-013 reconciliation).
- Hidden globals are anti-pattern (Architecture Rules §7.1).
- Manifest §4.12 places typed identity / audit dataclass ownership in Configuration & Identity.

#### 6.4.1 IdentityContext canonical shape (Batch 7 / Batch 2 follow-up)

```
IdentityContext (frozen typed dataclass — Configuration-owned):
  actor: str                        # required for audit; sanitized; 1-256 chars
                                    #   (renamed from prior `user` per Batch 7 / Database §12.1.8 audit alignment)
  actor_kind: ActorKind             # enum: USER | SYSTEM | SCHEDULER | RPC_CALLER | API_TOKEN
                                    #   classifies WHO the actor is (replaces the Role-only framing for audit purposes)
  scope: str                        # required (validated against RoleProfile.allowed_scopes); '*' allowed only via explicit caller intent
  ip: str | None                    # IPv4/IPv6 string for RPC path; None for local UI / scheduler / SYSTEM jobs
  request_id: str                   # required (RPC request id; SYSTEM jobs use deterministic generated id)
  correlation_id: str               # required (cross-process tracing id; equals request_id at the boundary unless a longer-running correlation already exists)
  source: IdentitySource | None = None
                                    # enum: rpc | local_ui | system | scheduler | maintenance — annotation for Logging / UI / observability;
                                    # not used as authorization evidence
```

Notes (per Batch 7 alignment):
- `actor_kind` is **distinct from `RoleProfile.name`**. `RoleProfile` describes the deployment role of the *process* (standalone / server / client). `ActorKind` describes the kind of *actor* on whose behalf this request is acting (USER vs SYSTEM vs SCHEDULER, etc.). A single server process running as `RoleProfile.name='server'` may receive both `actor_kind='USER'` (RPC requests) and `actor_kind='SYSTEM'` (scheduler-triggered jobs) within the same boot.
- `correlation_id` is **always required** in future runtime path. Communication generates it at request boundary (typically equal to the inbound `X-Correlation-ID` / `X-Request-ID` header, or a freshly-generated UUID4 if absent). SYSTEM / scheduler / maintenance jobs receive a deterministic correlation_id minted by Lifecycle (e.g., `system:job:<job-name>:<run-id>`).
- `source` field is *optional* at the type level (default `None`) but recommended for observability; UI never reads it for authorization decisions.

#### 6.4.2 AuditContext canonical shape (Batch 7 / Batch 2 follow-up)

`AuditContext` is the **subset** of `IdentityContext` that is durable in `history_log` audit rows. It is derived from `IdentityContext` by Application Services (NEVER constructed independently from a ContextVar). Configuration & Identity owns the typed dataclass.

```
AuditContext (frozen typed dataclass — Configuration-owned):
  actor: str                        # required (same field as IdentityContext.actor)
  actor_kind: ActorKind             # required (same enum)
  ip: str | None                    # nullable (same as IdentityContext.ip)
  scope: str                        # required (same as IdentityContext.scope)
  correlation_id: str               # required (carried verbatim from IdentityContext)
  request_id: str                   # required (carried verbatim from IdentityContext)
```

`AuditContext` does NOT carry `source` (operational annotation, not durable audit data). It does NOT carry credentials, tokens, or session state. The conversion is **lossless for audit purposes** — every `IdentityContext` field that audit needs lives in `AuditContext` with the same name and type.

Canonical conversion (Application Service code path):
```
audit_ctx = AuditContext.from_identity(identity_ctx, operation='case.update')
# returns AuditContext(actor=..., actor_kind=..., ip=..., scope=..., correlation_id=..., request_id=...)
```

**Database** receives `audit_ctx: AuditContext` as a required keyword argument on every audit-bearing write (`insert` / `update` / `delete_soft` / `restore` / `batch_update` / `mark_notified_batch` / `purge_old`). Missing `audit_ctx` → fail-close (`MissingAuditContextError`).

#### 6.4.3 Boundary adapters

- **Communication** middleware reads request headers → constructs `IdentityContext` → passes to Application Service. Communication is the only layer that may write request-scoped ContextVars (transitional / migration / Logging-correlation only).
- **Lifecycle** constructs SYSTEM `IdentityContext` for scheduler jobs / boot-phase jobs / maintenance jobs / DR-drill jobs. The SYSTEM identity has `actor='SYSTEM'`, `actor_kind=ActorKind.SYSTEM` (or `SCHEDULER` / `MAINTENANCE` per job), `ip=None`, `scope` = the active workspace scope (or a documented system scope), `request_id` and `correlation_id` minted deterministically (`system:<job-name>:<run-id>`).
- **Application Services** receive `IdentityContext` explicitly, derive `AuditContext` via `AuditContext.from_identity(identity_ctx, ...)`, and pass `audit_ctx` to Repository methods. They do NOT read ContextVars.
- **Database** receives explicit `audit_ctx`; fail-closes if missing; never reads ContextVars.
- **Business Logic** does NOT consume `IdentityContext` for normal pure-function rules. The only domain rules that may consult identity-classified inputs are scope-aware rules — and those receive `scope` as an explicit parameter (NOT the full IdentityContext).
- **UI** receives `IdentityContext`-derived display data via the Gateway Protocol; UI does NOT construct identity for back-end authorization.

#### 6.4.4 ContextVar discipline (Batch 7 explicit confirmation)

Allowed ContextVar use in future:
- (a) Communication request middleware writes `IdentityContext`-shaped ContextVars **only as transitional shims for current `history_db.current_user` / `current_ip` callers** during migration. Removal-gated; tracked in Communication future for elimination.
- (b) Logging correlation adapter reads a `correlation_id` ContextVar at log-emit time for log-line enrichment.

Forbidden ContextVar use in future:
- ❌ Database reads `current_user.get()` / `current_ip.get()` / `_current_scope_cv.get()` as authority.
- ❌ Services & Jobs Application Services read ContextVars for audit input (must receive explicit `IdentityContext`).
- ❌ Business Logic reads any ContextVar.
- ❌ UI reads ContextVars to bypass Gateway Protocol.
- ❌ "AuditContext derived from a ContextVar" wording (replaced by `AuditContext.from_identity(identity_ctx, ...)`).

#### 6.4.5 Risks

- Adding parameter to every method = signature change. Mitigation: introduce gradually with fail-close (no silent default-context fallback); migrate consumer call-sites in Services & Jobs / Communication / Lifecycle blueprints (tracked as out-of-scope follow-ups).

#### 6.4.6 Acceptance tests

- [ ] Repository methods accept `audit_ctx: AuditContext` parameter (per `02_database/future` §6.5 + §12.1.8).
- [ ] `IdentityContext.actor` field exists; the prior `user` field name is removed from Configuration future Architecture / Blueprint examples (only present in Resolution Notes / migration shims).
- [ ] `IdentityContext.actor_kind: ActorKind` enum exists with at least `USER`, `SYSTEM`, `SCHEDULER`, `RPC_CALLER` values.
- [ ] `IdentityContext.correlation_id` is required; missing at construction → ValidationError.
- [ ] `AuditContext` typed dataclass declared with field shape `actor` / `actor_kind` / `ip` / `scope` / `correlation_id` / `request_id` (per Database §12.1.8).
- [ ] `AuditContext.from_identity(identity_ctx, ...)` is the only canonical constructor path; `AuditContext.from_communication_context()` / `AuditContext.from_context_var()` are FORBIDDEN.
- [ ] CI grep: `current_user.get()` لا يُستَخدَم في Repository / Service / BL / UI code.
- [ ] CI grep: `from utils.app_state import` لا يُستَخدَم في Repository / Service / BL / UI code (only in Configuration internal + Communication migration shims).
- [ ] IdentityContext + AuditContext immutable (frozen dataclass / Pydantic frozen=True).
- [ ] Communication constructs IdentityContext at request boundary; Lifecycle constructs SYSTEM IdentityContext for scheduler / boot / DR-drill jobs.

### 6.5 Role / profile model

**Decision**: **Declarative `RoleProfile` registry with first-class `server` and `client` modes. Standalone retained as documented "single-machine deployment" mode (NOT dev-only) — but with explicit documentation of trade-offs vs server/client.**

**Why**:
- Current 3-role enum (R4-13) works but hardcoded.
- Standalone is real deployment mode (single-PC desktop installation) per Layer Map evidence.
- Server/client is multi-PC deployment per Layer Map.
- Adding role = code change currently. Future = Registry-driven.

**Migration from old role config**:
- existing `app_config.json` "role" field → `RoleProfile` lookup by name.
- backwards-compatible role names: `'standalone'`، `'server'`، `'client'`.
- Adding role = Registry entry only.

**Whether standalone remains first-class**:
- **Decision**: yes، standalone remains first-class.
- Reason: Layer Map declares 3 modes, standalone is documented use case (single-PC office).
- However: dynamic columns + multi-user features rely on server/client model. Standalone trade-offs documented in role profile (e.g., "standalone = no concurrent writers, simplified backup story").

**Risks**:
- Standalone code paths bloat. Mitigation: feature flags driven by RoleProfile capabilities, not `if role == 'standalone'`.

**Acceptance test**:
- [ ] Adding role = Registry change only، لا code branches.
- [ ] role-aware behavior driven by RoleProfile capability flags، not enum check.
- [ ] standalone → server migration documented as supported path.

---

## 7. Configuration Contracts

> **هذه contracts conceptual. لا code، لا exact API signatures. الهدف: ownership + responsibilities + failure modes.**

### 7.1 ConfigProvider

**Owns**: producing typed config objects from underlying storage.

**Conceptual outputs**:
- `DatabaseConfig` (host، port، database، user، password_secret_key، pool_size، timeouts)
- `CommunicationConfig` (server URL، tls_required، fingerprint، token_secret_key، rate limits)
- `ServerProfile` (bind_host، bind_port، token_registry، LAN discovery enabled)
- `ClientProfile` (server URL، token_secret_key، fingerprint)
- `LocalMachineConfig` (theme، start_on_boot، notifications_enabled، sentry_user_salt_secret_key)
- `SecurityConfig` (TLS settings، secret store backend choice، plaintext_prohibited=true)
- `StartupPreference` (auto_start: bool، quoted_path)
- `SettingsPolicy` (settable_surface for UI، read-only fields، secret-masked fields)
- **`DatePolicy`** (Batch 7 / Batch 6 follow-up — typed view consumed by Business Logic; preserves BL Architecture §6.3 + Blueprint §13.1 shape):
  - `format_priority: tuple[str, ...]`
  - `excel_handling: ExcelDateHandling` (canonical epoch base = `1899-12-30` per BL Blueprint §8.8 / RCG-005 / F-019)
  - `locale_months: tuple[MonthLocale, ...]`
  - `two_digit_year_cutoff: int` (default `2069`)
  - `input_prefixes: tuple[str, ...]` (default `("Due:", "NEW DEADLINE:", "Renewal Date:")` per BL Blueprint §8.4a / RCG-004 / F-018 — case-insensitive matching at parser; trailing colon part of prefix string; locale extension via Configuration data, not parser code)
  - `generation: int`
- **`ReadinessGateConfig`** (Batch 7 / Batch 3 follow-up — typed view consumed by Communication readiness middleware per Communication Blueprint §24a.3; defaults align with Lifecycle Blueprint §10.8 + Communication §23.11):
  - `retry_after_starting_seconds: int = 5`
  - `retry_after_stopping_seconds: int = 30`
  - `retry_after_not_ready_seconds: int = 30`
  - All values validated as positive integers; bounded maximum per existing config validation conventions; zero is FORBIDDEN.

Notes (Batch 7 ownership clarification):
- `DatePolicy` setting **values** are owned by Configuration (defaults + range / type / format / persistence + typed object construction); `DatePolicy` setting **meaning** (parser semantics — case-insensitive match, prefix-stripping order, fail-safe parse-failure) lives in Business Logic (BL Blueprint §8.4a). BL consumes the typed `DatePolicy` and never owns the configurable values.
- `ReadinessGateConfig` setting **values** are owned by Configuration; readiness **state** is owned by Lifecycle (per Lifecycle Architecture §21 + Communication Architecture §23.11 + Batch 3 reconciliation); route enforcement + 503 wire envelope is owned by Communication (per Communication Blueprint §24a). Configuration does NOT own readiness state, route middleware, or wire-error semantics.
- UI display labels for date input fields ("Deadline", "Due date") remain owned by UI / i18n catalog (Manifest §4.7); they are independent of `DatePolicy.input_prefixes` (which is a parser-input concern, not a display-label concern).

**Consumers**: each layer receives typed object via Lifecycle injection.

**Failure modes**:
- `ConfigError` on validation failure at load.
- `MissingRequiredSecretError` if required secret unavailable.
- `ConfigSchemaVersionMismatch` if version incompatible.

**Must NOT expose**:
- Raw dict access.
- File paths to config storage.
- Internal cache state.

### 7.2 SettingsDefinitionRegistry

**Owns**:
- All setting keys (typed enum or string-keyed registry).
- Defaults per setting.
- Allowed range / type / format.
- Ownership (`local` | `shared` | `secret`).
- `requires_restart: bool` (apply on restart vs immediate).
- `is_secret: bool` (masking policy for UI).

Required first-implementation registry coverage (Batch 7 — explicit confirmation):
- **Date / parsing settings** producing the `DatePolicy` typed view per §7.1: `date.format_priority`, `date.excel_epoch_base` (canonical default `1899-12-30` per BL Blueprint §8.8), `date.locale_months`, `date.two_digit_year_cutoff` (default `2069`), `date.input_prefixes` (default `("Due:", "NEW DEADLINE:", "Renewal Date:")` per BL Blueprint §8.4a / RCG-004 / F-018). Ownership = `shared` (or `local` if existing role-profile evidence justifies); `is_secret = false`; `requires_restart = false`; UI visibility = editable for `date.input_prefixes` and `date.format_priority`, read-only for the others initially.
- **Readiness-gate retry-after settings** producing the `ReadinessGateConfig` typed view per §7.1: `readiness.retry_after_starting_seconds` (default `5`), `readiness.retry_after_stopping_seconds` (default `30`), `readiness.retry_after_not_ready_seconds` (default `30`). All three: `type=int`, `range=ge:1, le:300`, ownership = `shared`, `is_secret = false`, `requires_restart = false`, `audit_policy = audit`. **Zero is FORBIDDEN** (zero would mean "retry immediately" which defeats the gate's purpose).

**Consumers**: ConfigProvider (loads + validates)، Database (Storage Repository validates writes against Registry)، UI (renders form fields based on Registry)، Business Logic (consumes typed `DatePolicy`)، Communication (consumes typed `ReadinessGateConfig` per Communication Blueprint §24a.3)، Lifecycle (consults readiness state authority — does NOT consume `ReadinessGateConfig` for its own state, only for sanity-check of bounds).

**Failure modes**:
- `UndefinedSettingError` on get/set of unregistered key.
- `OutOfRangeError` on write of value outside range.
- `WrongTypeError` on type coercion failure.

**Must NOT expose**:
- Mutable Registry (immutable after boot).
- Direct DEFAULTS list (only via lookup methods).

### 7.3 SecretProvider

**Owns**:
- `get(key) -> SecretValue` (raises if required and missing).
- `set(key, value)` (rotation-aware).
- `rotate(key) -> new_value` (atomic، notifies subscribers).
- `delete(key)` (removes from backend).
- `exists(key) -> bool` (without revealing value).

**Backend selection**: opaque to consumer. OS credential store preferred, encrypted fallback if OS unavailable, plaintext prohibited for required secrets.

**Consumers**: Communication (token verification)، Database (DB password retrieval at boot)، Logging (Sentry per-install salt).

**Failure modes**:
- `SecretUnavailableError` (required + missing).
- `SecretBackendError` (OS store inaccessible).
- `SecretCorruptedError` (cache integrity check fails).

**Must NOT expose**:
- Raw encrypted bytes.
- Backend file paths.
- Secret values to logs (logging integration must mask).

### 7.4 IdentityContextProvider + AuditContext (canonical — Batch 7)

**Owns**:
- `IdentityContext` typed dataclass — canonical shape per §6.4.1 (`actor`, `actor_kind`, `scope`, `ip`, `request_id`, `correlation_id`, `source`).
- `AuditContext` typed dataclass — canonical shape per §6.4.2 (`actor`, `actor_kind`, `ip`, `scope`, `correlation_id`, `request_id`).
- `ActorKind` enum (`USER`, `SYSTEM`, `SCHEDULER`, `RPC_CALLER`, `API_TOKEN`, plus extensions per evidence).
- `IdentitySource` enum (`rpc`, `local_ui`, `system`, `scheduler`, `maintenance`).
- factory: `IdentityContext.from_communication(request_metadata) -> IdentityContext` (Communication boundary adapter).
- factory: `IdentityContext.from_system(scope, job_name, run_id) -> IdentityContext` (Lifecycle SYSTEM constructor for scheduler / boot / DR-drill jobs; returns `actor='SYSTEM'`, `actor_kind=ActorKind.SYSTEM` or `SCHEDULER`/`MAINTENANCE`, `ip=None`, `correlation_id='system:<job-name>:<run-id>'`).
- factory: `AuditContext.from_identity(identity_ctx, operation=...) -> AuditContext` (Application Service derivation — the **only** canonical AuditContext constructor path; `from_communication_context()` / `from_context_var()` constructors are FORBIDDEN per Database §12.1.8 + RCG-003 / F-013).
- validation: `actor` sanitized + non-empty + ≤256 chars; `actor_kind` ∈ enum; `scope` ∈ `RoleProfile.allowed_scopes`; `ip` is valid IPv4/IPv6 or `None`; `correlation_id` non-empty; `request_id` non-empty.

**Consumers**: Communication middleware constructs `IdentityContext` from request metadata; Application Services derive `AuditContext` via `AuditContext.from_identity(...)` and pass `audit_ctx` to Repository methods; Lifecycle constructs SYSTEM `IdentityContext` for scheduler / boot / maintenance jobs; Database receives explicit `audit_ctx` per Database §12.1.8.

**Failure modes**:
- `MissingScopeError` (required `scope` absent at construction).
- `InvalidScopeError` (`scope` not in `RoleProfile.allowed_scopes`).
- `ActorSanitizationError` (`actor` value rejected — empty / too long / invalid characters).
- `MissingCorrelationIdError` (`correlation_id` empty at construction).
- `MissingAuditContextError` (raised by Database when an audit-bearing write receives `audit_ctx=None`; surfaced through Application Service for fail-loud handling).

**Must NOT expose**:
- Mutable `IdentityContext` / `AuditContext`.
- Direct ContextVar access (boundary adapter only — see §6.4.4).
- Construction of `AuditContext` independent of an explicit `IdentityContext` (forbidden constructor paths listed in §6.4.4).

### 7.5 ScopeProvider

**Owns**:
- Active scope per process (persistent setting، loaded at boot).
- Allowed scopes set (declared in Registry).
- `get_active() -> str`.
- `set_active(scope)` (validates against allowed، persists، publishes event).
- Fail-closed لو scope missing or ambiguous.

**Consumers**: UI displays active scope، Configuration persists، Lifecycle loads on boot.

**Failure modes**:
- `ScopeNotAllowedError` on set of unknown scope.
- `ActiveScopeUnsetError` on get when not initialized (fail-closed).

**Must NOT expose**:
- Wildcard scope semantics (callers explicitly pass `'*'` if needed، not via ScopeProvider).
- Hidden default scope.

### 7.6 ConfigMigrationContract

**Owns**:
- `current_schema_version() -> int`.
- `apply_migrations(from_version, to_version)`.
- backup-before-migrate.
- failure rollback.
- migration validation (post-migration checks).

**Consumers**: Lifecycle (boot triggers check + apply if mismatch).

**Failure modes**:
- `MigrationFailedError` (preserves pre-migration state via backup).
- `SchemaVersionMismatchError` (config newer than runtime supports).

**Must NOT expose**:
- Direct DDL / file mutation API.
- Migration revision details to non-migration callers.

---

## 8. Database Boundary Contract

Per Database/future approved baseline + `02_database/future/01_database_implementation_blueprint.md §6`:

### 8.1 How `DatabaseConfig` is produced

- Configuration loads config + retrieves DB password via SecretProvider.
- Constructs typed `DatabaseConfig`:
  ```
  DatabaseConfig:
    host: str
    port: int
    database: str
    user: str
    password: SecretValue (resolved at construction)
    pool_size: int (default 10)
    connection_timeout: float
    statement_timeout: float
    schema: str (default 'public')
  ```
- `password` resolved by SecretProvider — Configuration NEVER stores plaintext password directly in `DatabaseConfig` source storage.

### 8.2 Whether DB credentials in SecretProvider or config file

- **DB password = secret** (stored in OS credential store via SecretProvider).
- **DB host/port/database/user = config** (in config file).
- `DatabaseConfig` constructor resolves `password` from SecretProvider using a `password_secret_key` reference.

### 8.3 How Database receives config via injection

```
# Lifecycle boot:
config = config_provider.load()
db_config = config.database  # typed DatabaseConfig
database.initialize(db_config)
```

- Database NEVER reads config file directly.
- Database NEVER calls SecretProvider directly (Configuration mediates).
- Database NEVER imports `app_config`، `local_settings`، or `settings_db` (NOTE: `settings_db` becomes `SettingsStorageRepository` owned by Database per Manifest §4.5 — but Database doesn't import "settings module" as Configuration concept).

### 8.4 How Database avoids importing config modules

- Static check: `from utils import app_config` in Database modules → CI fail (per `02_database/future` §6.7).
- Static check: `from utils import local_settings` in Database modules → CI fail.
- All DB-relevant settings injected via `DatabaseConfig` parameter at initialize.

### 8.5 How settings meaning stays here while storage in Database

- Configuration owns Registry (key + meaning + default + range).
- Database provides `SettingsStorageRepository` (storage adapter).
- Storage Repository validates writes against Registry on every write.
- Reads return raw values from storage; consumers receive typed via Configuration coercion.

### 8.6 How settings generation / caching interacts with Database storage

- Storage Repository exposes `get_generation()` (per `02_database/future` §7.3).
- Configuration cache observes generation counter.
- Stale-detect via generation snapshot (M-01 pattern preserved).
- Post-write hook fires synchronously after Storage commit, notifies Configuration cache subscribers.

### 8.7 How audit context reaches Database through Application Service contracts

Per `02_database/future` §6.5 + `02_database/future/01 §9`:
- Application Service constructs `IdentityContext` from Communication-set boundary adapter.
- Application Service passes `audit_ctx: IdentityContext` parameter to Repository methods.
- Database Repository writes audit row with `audit_ctx` as content (per Manifest §4.1).
- Database NEVER imports `app_state` ContextVar directly.

### 8.8 How scope is passed to Repository methods

- `IdentityContext.scope` field.
- Application Service passes IdentityContext to Repository.
- Repository uses `scope` for query filtering (per-scope independence).
- لا silent default scope; missing scope → fail-closed.

### 8.9 What must happen if config invalid at boot

- Configuration validates on load.
- Invalid → raises `ConfigError` with specifics.
- Lifecycle catches → logs to stderr/native UI dialog (logger may not be initialized yet).
- `sys.exit(1)` (consistent with current F-002/F-003 fail-loud pattern).
- Database NOT initialized.

### 8.10 What must happen if secrets unavailable

- SecretProvider.get(required_key) → raises `SecretUnavailableError`.
- Configuration boot aborts loud.
- لا "degraded mode" with missing required secret.
- Optional secret missing → degraded acceptable (e.g., Sentry skipped).

### 8.11 Explicit confirmations

- ✅ Database does NOT own settings meaning.
- ✅ Database does NOT own secret storage.
- ✅ Database does NOT own current user / current IP semantics.
- ✅ Database may store settings values but not define their meaning.
- ✅ Database receives `DatabaseConfig` via injection, never imports Configuration modules.

---

## 9. Communication Boundary Contract

### 9.1 Server URL

- `CommunicationConfig.server_url` typed.
- For client mode: server URL injected at boot.
- For server mode: bind_host + bind_port injected.

### 9.2 Server certificate / fingerprint

- `CommunicationConfig.fingerprint` for client TLS pinning.
- Configuration owns fingerprint storage (config file or secret).
- Communication consumes via injection — لا direct file read.

### 9.3 Auth token

- `CommunicationConfig.token_secret_key` references SecretProvider key.
- Communication retrieves token via injected SecretProvider — لا direct secret_store import.
- Token validation logic = Communication (rpc_app `_check_auth`).
- Token storage = Configuration (SecretProvider).

### 9.4 Pairing / invite token

- Pairing tokens generated by Communication (Security primitive).
- Stored via SecretProvider (Configuration).
- Pairing protocol = Communication.

### 9.5 Client / server role

- `CommunicationConfig.role: Role` injected.
- Communication consumes — لا role detection logic in Communication.

### 9.6 Request user identity

- Communication middleware reads `X-Caller-User` header → constructs IdentityContext.
- IdentityContext propagated via Application Service contract.
- لا direct ContextVar.set() outside Communication boundary code.

### 9.7 Current IP

- Communication middleware reads `request.client.host` → IdentityContext.ip.
- Same propagation as user.

### 9.8 Token rotation

- Configuration `SecretProvider.rotate(token_key)`.
- Configuration publishes rotation event.
- Communication subscribes — clears token cache (F-14 preserved).
- Old token invalidated atomically.

### 9.9 Secret retrieval

- Communication consumes SecretProvider.get(key) only at startup or rotation.
- لا runtime secret read on every request (cached after retrieval).
- Token verification compares request value to cached token.

### 9.10 Failure behavior if token invalid / missing

- Token missing in SecretProvider at boot → boot aborts loud.
- Token invalid format → boot aborts loud.
- Request with invalid token → 401 (Communication owns response).

### 9.11 Explicit prevention

- ❌ Communication deciding where secrets stored (SecretProvider hides backend).
- ❌ Communication mutating config directly without contract (لا `app_config.update()` calls).
- ❌ Client bypassing server by reading Database config (Database access requires Communication boundary).
- ❌ `_RemoteModule`-style role mutation (sys.modules monkey-patch) — anti-pattern from current.

---

## 10. UI Boundary Contract

### 10.1 UI displays settings + captures input

- UI receives `SettingsPolicy` describing settable surface.
- UI renders form fields based on Registry metadata (type، range، required).
- UI captures user input، passes to Configuration write API.

### 10.2 UI does NOT own setting meaning / defaults / ranges

- UI looks up defaults from Registry.
- UI looks up validation ranges from Registry.
- لا hardcoded defaults in UI form code.

### 10.3 UI receives validation errors from Config / Identity contracts

- Configuration write API returns typed error (`OutOfRangeError`، `WrongTypeError`).
- UI translates error to user-visible message via messages catalog (UI / i18n).

### 10.4 UI does NOT write config files directly

- لا `local_settings.set()` or `app_config.update()` from UI.
- All writes go through Configuration write API.

### 10.5 UI does NOT read secrets directly

- Secrets masked by SecretProvider in UI display.
- Secret display = "•••••" or "Set" boolean.
- Rotation UI calls Configuration `rotate_token()` API; result not shown.

### 10.6 UI does NOT decide role / server / client behavior directly

- First-run wizard collects user input → passes to Configuration.
- Configuration validates + persists role.
- Lifecycle reads role on boot → determines behavior.
- لا `if user_chose_server: ...` logic in UI persistence.

### 10.7 First-run UI is presenter / controller, not owner

- UI orchestrates user flow (capture input، display progress).
- Configuration owns "what's required per role" (Registry).
- Communication generates token (Security primitive).
- Lifecycle handles boot transition.
- لا late-wizard restart workaround.

---

## 11. Services & Jobs Boundary Contract

### 11.1 Settings consumed by Services

- Import settings (batch size، format detection thresholds).
- Backup settings (retention count، secondary path).
- Notification settings (enabled، quiet hours).
- Scheduler settings (intervals).

### 11.2 Current scope context

- Services receive IdentityContext via Application Service contract.
- Lifecycle constructs SYSTEM IdentityContext for scheduler / boot / DR-drill jobs (e.g. `IdentityContext(actor='SYSTEM', actor_kind=ActorKind.SCHEDULER, ip=None, scope=..., request_id='system:<job-name>:<run-id>', correlation_id='system:<job-name>:<run-id>')`) — see §6.4.3 + Blueprint §8.5.

### 11.3 Current actor context if needed

- Services consume `IdentityContext.actor` (canonical name — renamed from prior `user` per Batch 7 / Database §12.1.8 audit alignment) for audit attribution; `actor_kind` is also available where actor classification is needed.
- Application Services derive `AuditContext` via `AuditContext.from_identity(identity_ctx, operation=...)` and pass `audit_ctx` to Repository writes (per §6.4.2).
- لا `current_user.get()` direct call in Services (per §6.4.4 ContextVar discipline — ContextVars are NOT future authority for Services).

### 11.4 No direct settings_db access

- Services consume `SettingsPolicy` or specific config object.
- لا `from modules import settings_db` in Services.
- Settings Storage Repository consumed only via Application Service composing.

### 11.5 No direct app_config access

- Services receive ServiceConfig (or feature-specific subset) via injection.
- لا `from utils import app_config` in Services.

### 11.6 Configuration changes and cache invalidation

- Services subscribe to settings change events (per §16).
- On change event، Service refreshes its local settings snapshot.
- Generation guard ensures stale-read detection.

---

## 12. Local vs Shared Settings Strategy

### 12.1 Categorization

| Setting type | Example | Owner | Storage | Consumer | Notes |
|--------------|---------|-------|---------|----------|-------|
| **Server URL** | `https://server.local:8000` | Configuration & Identity | local file (client mode) OR derived (server mode) | Communication client | per-machine for client; not stored on client for server |
| **DB host/port/name** | `db.server.local:5432/tradem` | Configuration & Identity | local file OR shared config | Database (via DatabaseConfig) | per-deployment، typically same across clients |
| **DB credentials (password)** | `••••••` | Configuration & Identity | OS credential store (SecretProvider) | Database (via DatabaseConfig.password resolution) | secret، never plaintext |
| **Auth token** | `••••••` | Configuration & Identity | OS credential store (SecretProvider) | Communication | secret، rotation-aware |
| **UI theme** | `'glassmorphism_light'` | Configuration & Identity | local file (LocalMachineConfig) | UI | per-machine (current pattern preserved) |
| **Window geometry** | `{x: 100, y: 200, w: 1024, h: 768}` | Configuration & Identity | local file | UI | per-machine، per-window |
| **Notification preference (per-PC)** | `true` | Configuration & Identity | local file | Notifier (Services) | per-PC opt-out (R3-6 preserved) |
| **Notification thresholds (shared)** | `alert=30، danger=7` | Configuration & Identity | DB-backed (shared) | Business Logic | same across all clients |
| **Import defaults** | `batch_size=500` | Configuration & Identity | DB-backed | Services | shared، configurable |
| **Backup path** | `C:\TrademarkBackups` | Configuration & Identity | local file (server-mode only) | Services (backup job) | per-server |
| **Backup retention count** | `30` | Configuration & Identity | DB-backed | Services | shared policy |
| **Current scope (active)** | `'trademarks'` | Configuration & Identity | local file (per-machine UI singleton) OR DB-backed (server) | UI، Lifecycle | persistence model differs by role |
| **Role / profile** | `'server'` | Configuration & Identity | local file | Lifecycle | per-machine، set at first-run |
| **Startup preference** | `auto_start=true` | Configuration & Identity | local file (preference) | Lifecycle (executes Registry write) | per-machine |
| **TLS fingerprint (client mode)** | `sha256:....` | Configuration & Identity | local file | Communication client | per-server-trust |
| **Sentry DSN** | `https://...@sentry.io/...` | Configuration & Identity | DB-backed (shared) | Logging | shared (opt-in per Manifest §4.4) |
| **Sentry user salt** | `••••••` | Configuration & Identity | OS credential store (SecretProvider) | Logging | secret per-machine، per-install (`CFG-SEC-01` — renamed from legacy `F-008` per Batch 13 / F-026) |
| **error_reporting_enabled** | `true` | Configuration & Identity | DB-backed (shared) | Logging | shared opt-in |

### 12.2 Boundary enforcement

- Registry declares `ownership` per setting.
- Configuration write API routes by ownership:
  - `local` → LocalMachineConfig storage.
  - `shared` → SettingsStorageRepository (Database).
  - `secret` → SecretProvider.
- Cross-store write rejected at API level.

### 12.3 Per-user vs per-scope

- Per-user settings = local file (single-user desktop) OR per-user table in DB (future multi-user).
- **Initial scope**: per-machine = single-user. Multi-user per-machine deferred.
- Per-scope (workspace) settings: stored in DB-backed، scope-keyed.

---

## 13. Secrets Architecture

### 13.1 What counts as a secret

- Authentication tokens (RPC bearer tokens).
- DB passwords.
- TLS private keys (if locally generated).
- Per-install entropy (Sentry user salt, `CFG-SEC-01` — renamed from legacy `F-008` per Batch 13 / F-026 marker namespace cleanup).
- Pairing tokens (transient، short-lived).

NOT secrets:
- TLS certificate fingerprints (public).
- Server URLs.
- User identifiers.

### 13.2 Where secrets stored

- **Primary**: OS credential store (DPAPI on Windows، Keychain on macOS، libsecret on Linux).
- **Fallback**: encrypted file (Fernet + per-install entropy + scrypt KDF — Tier 2 current preserved as backend option).
- **Plaintext PROHIBITED for required secrets**.

### 13.3 Encryption strategy

- OS credential store handles encryption transparently.
- Encrypted file fallback uses Fernet (AES-128-CBC + HMAC-SHA256) + scrypt KDF.
- Per-install entropy file (32-byte, F-27 preserved).
- Cache integrity check via SHA-256 (F-027 preserved).

### 13.4 OS credential store vs encrypted fallback

- Configuration loader detects OS store availability at boot.
- Available → primary backend.
- Unavailable + encrypted file allowed → fallback.
- Unavailable + encrypted file disabled (production policy) → fail-closed.

### 13.5 Plaintext prohibition

- لا plaintext storage for required secrets (token، DB password).
- Optional secrets (e.g., Sentry DSN if app-wide opt-in) stored in DB-backed shared config (not "secret" but config — visibility documented).
- لا silent downgrade to plaintext if encryption fails.

### 13.6 Rotation strategy

- `SecretProvider.rotate(key) -> new_value`:
  1. Generate new value.
  2. Store new value in backend.
  3. Invalidate old value atomically.
  4. Publish rotation event.
- Consumers (Communication) subscribe + refresh cache.
- Old token invalidated immediately (F-14 preserved).

### 13.7 Backup / restore for secrets

- OS credential store has its own backup story (system-level).
- Encrypted file: backed up with encrypted bytes (entropy file separate).
- Restore on new machine: requires migration of entropy file + encrypted file.
- Cross-machine secret transfer NOT automatic (security boundary).

### 13.8 What happens if secret missing

- `SecretProvider.get(required_key) → raises SecretUnavailableError`.
- Boot fails loud.
- Recovery: operator re-supplies secret via setup tool.

### 13.9 What happens if token corrupted

- Cache integrity check fails (F-027).
- `SecretCorruptedError` raised.
- Boot fails loud.
- Recovery: rotate token via setup tool.

### 13.10 What happens on machine transfer

- New machine = new entropy file = old encrypted secrets unreadable.
- Operator must re-establish secrets (token rotation، DB password re-entry).
- Documented as expected behavior — security feature.

### 13.11 How secrets never logged

- SecretValue type masks repr/str (`SecretValue('•••')`).
- Logger configuration scrubs known secret keys (Logging owns redaction policy per Manifest §4.1).
- Configuration logging integration ensures secret values never serialized.

### 13.12 How secrets never exposed to UI except masked

- UI receives `SecretValue` wrapper, repr = "•••".
- UI may show "Set" / "Unset" boolean.
- Rotation UI shows "Rotated successfully" without revealing new value.
- Display of secret value requires explicit "Reveal" action (logged، rate-limited).

### 13.13 Acceptance criteria

- [ ] Boot with missing required secret → aborts loud.
- [ ] لا plaintext file written for token/password.
- [ ] Secret rotation atomic + old value invalidated.
- [ ] Logger output never contains secret value (CI grep test).
- [ ] UI display shows masked secret only.
- [ ] Cache integrity check rejects tampered secret.

---

## 14. Identity / Scope Architecture

### 14.1 Current actor model (canonical — Batch 7 alignment)

- `IdentityContext.actor: str` (sanitized، length-bounded — renamed from prior `user` per Batch 7 / Database §12.1.8 audit alignment; see §6.4.1).
- `IdentityContext.actor_kind: ActorKind` enum classifies the actor (`USER` / `SYSTEM` / `SCHEDULER` / `RPC_CALLER` / `API_TOKEN`); see §6.4.1.
- Source: Communication middleware reads `X-Caller-User` header → constructs `IdentityContext(actor=..., actor_kind=ActorKind.USER, ...)` per §6.4.3.
- For non-RPC paths (Lifecycle scheduler / boot / DR-drill jobs): `actor='SYSTEM'`, `actor_kind=ActorKind.SCHEDULER` (or `SYSTEM` / `MAINTENANCE` per job).
- For server-local UI actions (server mode): `actor` from local OS authentication if applicable; otherwise `'LOCAL_UI'`; `actor_kind=ActorKind.USER`.

### 14.2 System / admin / user identity

- Initial scope: single-user-per-machine (current pattern).
- Multi-user per-machine deferred.
- Admin actions (e.g., schema migration) attributed to `'SYSTEM'` or operator initiating boot.

### 14.3 Server-client identity

- Client identifies itself to server via:
  - Bearer token (RPC auth).
  - X-Caller-User header (operator name).
  - Token registry maps token → token_id (Communication audits attribute by token_id).

### 14.4 Scope / workspace identity

- Allowed scopes declared in Registry (e.g., `['trademarks', 'law']`).
- Active scope = persistent setting (per-machine for standalone, per-server for server).
- Per-request scope = explicit X-Caller-Scope header (mandatory، F-003 preserved).

### 14.5 Active / current scope

- Active scope: process-wide default (UI default، server-mode default).
- Current scope: per-request override (RPC).
- Current overrides Active when set (current pattern preserved).

### 14.6 Fail-closed behavior

- Missing X-Caller-Scope on RPC → 400 Bad Request (F-003 preserved).
- Wildcard scope (`'*'`) refused unless explicit caller (e.g., admin search across scopes).
- Invalid scope value → rejected loud.

### 14.7 Scope propagation to Database

- IdentityContext.scope included in Repository contract calls (per `02_database/future` §6.5).
- Database queries filter by scope.
- Cross-scope reads rejected unless `scope='*'` explicitly passed.

### 14.8 Scope propagation to Services

- Services receive IdentityContext via Application Service contract.
- Per-scope job execution (e.g., scope-specific scheduling).

### 14.9 Scope visibility in UI

- UI shows active scope in toolbar (current pattern preserved).
- UI scope switcher persists via Configuration write API.
- UI does NOT own scope state — Configuration owns.

### 14.10 ContextVar vs explicit context boundary

- Communication middleware: ContextVar for per-request state (allowed، existing pattern R7-1).
- Beyond Communication boundary: explicit IdentityContext parameter required.
- لا ContextVar.get() in Repository / Service / UI code.

### 14.11 Explicitly avoided

- ❌ Hidden global active scope (current `_active_scope` global).
- ❌ Silent default scope (fail-closed if missing).
- ❌ Cross-scope reads without explicit `scope='*'`.
- ❌ Wildcard scope unless explicitly allowed.
- ❌ Client-forged user identity (Communication validates token + populates IdentityContext، client cannot override).

---

## 15. Configuration Loading and Validation Flow

### 15.1 Future boot flow

```
Lifecycle.boot():
  1. Configuration.load_local_machine_config()
     → reads local file
     → validates schema_version
     → constructs LocalMachineConfig (typed)

  2. Configuration.determine_role()
     → reads role from LocalMachineConfig
     → loads RoleProfile from Registry
     → validates required fields per role

  3. Configuration.load_secrets()
     → constructs SecretProvider with backend selection
     → resolves required secrets per RoleProfile
     → fail-closed if required missing

  4. Configuration.validate_full_schema()
     → walks all loaded settings
     → validates types, ranges, format
     → fail-closed on invalid

  5. Configuration.construct_typed_objects()
     → DatabaseConfig (DB password resolved via SecretProvider)
     → CommunicationConfig (token via SecretProvider)
     → ServerProfile / ClientProfile (depending on role)
     → ServicesConfig
     → SettingsPolicy

  6. Lifecycle.inject_database_config(DatabaseConfig)
     → database.initialize(DatabaseConfig)
     → Database runs migrations + integrity check

  7. Lifecycle.inject_communication_config(CommunicationConfig)
     → Communication initialize

  8. Lifecycle.inject_settings_policy(SettingsPolicy)
     → UI / Services receive settable surface

  9. Configuration.load_shared_settings_from_database()
     → Storage Repository populated by Database
     → Configuration cache initialized via Storage

  10. Lifecycle.app_ready()
```

### 15.2 Failure behavior

- Step 1 fail (corrupt local file): backup-restore attempt; if no backup, fail loud at native UI dialog.
- Step 2 fail (role missing or invalid): fail loud, prompt re-setup.
- Step 3 fail (required secret missing): fail loud, prompt re-supply.
- Step 4 fail (schema validation): fail loud, error report includes field + reason.
- Step 5 fail (typed construction): fail loud, indicates which config object.
- Step 6 fail (database initialize): fail loud, may trigger recovery dialog (Database recovery primitive).
- Step 9 fail (shared settings load): degraded mode possible (use Registry defaults), logged loud.

### 15.3 Error reporting

- Configuration errors raised as typed exceptions with code + context.
- Lifecycle catches → presents user-visible dialog via UI / messages catalog.
- Logs to stderr (logger may not be initialized yet).

### 15.4 Recovery path

- Backup-restore for corrupt local file.
- Re-setup wizard for missing role or required secrets.
- Migration tool for schema_version mismatch.

### 15.5 First-run path

- Step 1: no local file → first-run mode.
- UI wizard captures: role، server URL (if client)، token (generated if server).
- Configuration validates + persists.
- لا late-wizard restart — boot continues to step 2.

### 15.6 Config migration / version check

- Step 1 sub-step: check schema_version field.
- If older than current code supports: Configuration.run_migrations(from_version, to_version).
- Backup before migrate.
- Migration failure → restore backup + fail loud.

---

## 16. Config Change / Cache Invalidation Strategy

### 16.1 Settings requiring restart

- Role changes (standalone ↔ server ↔ client).
- Database connection details (host، port، database).
- TLS certificate / fingerprint.
- Secret store backend (DPAPI ↔ Fernet).

These declared `requires_restart=true` in Registry.

### 16.2 Settings applying immediately

- UI theme.
- Notification preference (per-PC opt-out).
- Notification thresholds.
- Backup retention.
- Logger level.

### 16.3 Generation counters

- Per-storage generation counter (LocalMachineConfig: file mtime + version, DB: counter column).
- Counter increments on every write.
- Consumers compare snapshot generation vs current to detect stale reads.

### 16.4 Post-write hooks

- Storage Repository fires synchronous post-commit hook (per `02_database/future` §7.4).
- Configuration cache subscribers receive notification.
- Cache invalidated synchronously before next read.

### 16.5 Cache invalidation

- Synchronous: post-write hook clears cache before write returns.
- Cross-process: event_bus secondary channel for multi-client invalidation (server publishes, clients consume).

### 16.6 Subscribers / consumers

- Communication subscribes to token rotation events.
- UI subscribes to theme changes (immediate apply).
- Business Logic subscribes to threshold changes.
- Logging subscribes to error_reporting_enabled changes.

### 16.7 Rollback if invalid update

- Invalid write rejected at API level (validation against Registry).
- Storage transaction rolled back.
- Cache not invalidated (still old value valid).

### 16.8 Audit of config changes

- Each write generates audit entry via Database audit Repository (per Manifest §4.1).
- Audit fields: key، old_value (masked if secret)، new_value (masked if secret)، user، ip، timestamp.
- Secret value writes audited as "rotated" without value.

### 16.9 Avoided

- ❌ Stale settings cache (post-write hook synchronous + generation guard).
- ❌ Manual sync drift (Registry single source).
- ❌ Async event-only without guarantee (synchronous hook is primary، event_bus secondary).
- ❌ Silent partial config update (atomic write under single lock، F-29 preserved).

---

## 17. Anti-patterns Avoided

| Anti-pattern | Current location | How future avoids |
|--------------|------------------|-------------------|
| Database importing app_config | `database.py:631-637` (WAL settings) | DatabaseConfig injected at initialize; static check forbids `from utils import app_config` in Database modules. |
| Database importing settings_db | `database.py:209-213` (`_resolve_connection_timeout`) | Timeouts in DatabaseConfig; static check forbids. |
| Settings meaning split across modules | setting_keys + settings_db + UI form code | Single Registry as source of truth; DB validates writes against Registry. |
| Secret plaintext fallback | secret_store Tier 3 plaintext WARNING | Plaintext PROHIBITED for required secrets; fail-closed if encryption unavailable. |
| Silent secret downgrade | Tier 3 fallback if Fernet unavailable | لا silent downgrade; explicit error + boot abort. |
| Hidden app_state globals | 4 concerns mixed (scope + import slot + pause + active scope) | Split into 4 modules with explicit ownership; ContextVars limited to Communication boundary. |
| Role-specific runtime monkey-patching | `_RemoteModule` sys.modules mutation | Role determined at boot via Configuration; لا runtime sys.modules mutation. |
| UI writing config directly | `settings_window` calls update_atomic + local_settings.set | UI uses Configuration write API; static check forbids direct config module imports in UI. |
| Communication owning secret storage | secret_store consumed by Communication code | SecretProvider owned by Configuration; Communication consumes via injection. |
| Services reading raw config files | scheduler reading from app_config | Services receive ServicesConfig via injection. |
| Settings cache without generation guard | (mostly addressed via DB-02 + M-01) | Generation counter mandatory at Storage Repository level. |
| Comments as invariants | F-NNN markers as enforcement | Tests + types + assertions; markers documentation only. |
| Duplicated defaults | DEFAULTS in setting_keys + DB + UI | Single Registry; DB CHECK constraints generated from Registry. |
| Path validation scattered | path_safety used differently per caller | path_safety as Shared Foundation primitive; Configuration consumes uniformly. |
| Messages treated as Configuration ownership | utils/messages.py was Identity touched-by | UI / i18n owns; Configuration raises typed exceptions, UI translates. |
| Startup_manager mixed with settings meaning | startup preference + Registry op in same module | Split: Configuration owns preference، Lifecycle owns Registry op. |

---

## 18. Required Behavioral Guarantees

| Guarantee | Current behavior | Future requirement | Owner / consumer | Acceptance criteria |
|-----------|------------------|---------------------|-------------------|---------------------|
| **Typed config validation** | raw dict + ad-hoc validation | typed objects validated against Registry at load + write | Configuration produces, Lifecycle injects | لا `app_config.get()` outside Configuration; type-check at boundaries |
| **Fail-closed invalid config** | F-002/F-003 ConfigError raised + boot abort | preserved as future invariant | Configuration raises, Lifecycle aborts boot | Boot test: invalid config → loud abort |
| **No plaintext secrets** | Tier 3 plaintext WARNING-only | prohibited for required secrets | Configuration / SecretProvider | Static check: لا plaintext path for required keys |
| **Token rotation** | F-14 cache clear on rotation | atomic + event-driven cache invalidation | Configuration rotates, Communication subscribes | Rotation test: old token rejected immediately |
| **Config atomic update** | F-29 update_atomic under single lock | preserved as invariant | Configuration | Concurrent write test: لا partial update visible |
| **Settings generation guard** | M-01 + DB-02 + HI-2 post-write hook | preserved + extended to all storage backends | Configuration cache + Storage Repository | Generation increments atomically; cache miss after write |
| **Local/shared settings boundary** | local_settings vs app_config vs settings_db | strict via Registry-declared ownership | Configuration enforces | Cross-store write test: rejected at API level |
| **Active scope isolation** | R7-1 ContextVar + active_scope global | explicit IdentityContext parameter | Configuration provides shape, Communication populates, Repositories consume | لا `current_user.get()` in Repository code |
| **Current user / IP propagation** | ContextVars in middleware | IdentityContext explicit parameter beyond Communication boundary | Configuration shape، Communication populates، consumers consume via parameter | Audit row contains explicit IdentityContext, not ContextVar.get() |
| **No Database import of config modules** | violated currently | static check + injection-only | Database via DatabaseConfig | Static check: لا `from utils import app_config` in Database modules |
| **No direct UI config writes** | settings_window mutates directly | UI uses Configuration write API | UI as consumer | Static check: لا direct config module mutation in UI |
| **Config migration safety** | only APP_VERSION (RPC negotiation) | schema_version + forward-only migrations + backup-before-migrate | Configuration ConfigMigrationContract | Migration failure → restore backup + fail loud |
| **First-run safe initialization** | MAIN-11 late-wizard restart workaround | first-run completes without restart | UI orchestrates، Configuration validates، Lifecycle transitions | First-run test: لا app restart |
| **Startup preference safety** | always-quote path (MAIN-11) preserved | preference owned by Configuration، executed by Lifecycle | Configuration stores، Lifecycle applies | Static check: Configuration لا تَستورِد winreg |
| **Path safety** | path_safety primitives | Shared Foundation primitive consumed uniformly | Shared Foundation, Configuration consumes | Path validation uniform across all callers |
| **Redaction / no secret logging** | Logging integration scrubs sensitive_keys | SecretValue type + Logger redaction | Configuration types، Logging redacts | CI grep: لا secret value in log output |

---

## 19. Technology Decision Summary

| Area | Decision | Why | Risk | Acceptance test |
|------|----------|-----|------|-----------------|
| **Typed config model** | Typed objects (framework deferred — Pydantic / dataclass / attrs at implementation phase) | Eliminates raw dict drift، type-safe boundary، required by `02_database/future` | Framework choice still open | Static type check at boundary |
| **Settings registry** | Single SettingsDefinitionRegistry as source of truth | Eliminates ME-3 manual sync drift، single Defaults source | Adding setting requires Registry change | لا duplicated DEFAULTS test |
| **Local / shared split** | Strict boundary via Registry-declared ownership | Eliminates current ambiguity (app_config mixing local + shared) | Migration of existing settings to correct store | Cross-store write rejection test |
| **Secrets storage** | OS credential store primary + encrypted file fallback + plaintext PROHIBITED for required | Eliminates Tier 3 plaintext gap، preserves F-004 / F-27 / F-027 invariants | Cross-platform OS store complexity | Required secret missing → boot abort |
| **Identity / context** | Explicit IdentityContext parameter + ContextVar adapter limited to Communication boundary | Eliminates hidden globals، required by Database/future | Refactor wide | لا `current_user.get()` outside Communication |
| **Role / profile** | Declarative RoleProfile in Registry | Eliminates hardcoded `_REQUIRED_BY_ROLE` | Adding role = Registry only | Role-aware behavior driven by RoleProfile capabilities |
| **DatabaseConfig injection** | Configuration produces، Lifecycle injects، Database consumes | Required by `02_database/future` | Boot sequence ordering | Database boot without app_config import |
| **Config migration / versioning** | schema_version + forward-only + backup-before-migrate + Alembic-style? | Eliminates "no schema versioning" gap | Migration tooling complexity | Failed migration → backup restored |
| **Cache invalidation** | Synchronous post-write hook + generation counter + event_bus secondary | Eliminates stale cache | Subscriber discipline | Cache miss after write within process |

---

## 20. Acceptance Criteria

### 20.1 Boot-time guarantees

- [ ] Invalid config schema → boot aborts with explicit field + reason.
- [ ] Missing required field for current role → boot aborts loud.
- [ ] Out-of-range value → boot aborts loud.
- [ ] Missing required secret → boot aborts loud.
- [ ] Schema version mismatch → migration runs OR boot aborts.
- [ ] Migration failure → backup restored + boot aborts.

### 20.2 Cross-layer guarantees

- [ ] Database receives DatabaseConfig via injection only.
- [ ] Static check: لا `from utils import app_config` in Database modules.
- [ ] Static check: لا `from utils import settings_db` in Database engine modules.
- [ ] Static check: لا `from utils.app_state import current_user/current_ip` in Repository code.
- [ ] Static check: لا direct config module mutation in UI.
- [ ] Communication receives token via SecretProvider, not direct file read.

### 20.3 Settings discipline

- [ ] Single Registry entry per setting (لا duplicated DEFAULTS).
- [ ] Adding setting = Registry change only.
- [ ] Storage Repository validates writes against Registry.
- [ ] Cross-store write (local key to shared store) rejected at API level.
- [ ] Generation counter increments on every write.
- [ ] Cache invalidated synchronously after write.

### 20.4 Secrets discipline

- [ ] Token never appears in logs (CI grep).
- [ ] Secret rotation invalidates old value atomically.
- [ ] لا plaintext file written for token / DB password.
- [ ] Required secret missing → boot fails (لا degraded mode).
- [ ] Optional secret missing → degraded mode logged (e.g., Sentry skipped).

### 20.5 Identity / scope discipline

- [ ] Scope missing in RPC → 400 fail-closed (F-003 preserved).
- [ ] Cross-scope read attempt rejected unless explicit `scope='*'`.
- [ ] IdentityContext immutable after construction.
- [ ] Audit row contains explicit IdentityContext، not ContextVar.get() result.

### 20.6 First-run + migration

- [ ] First-run completes without app restart.
- [ ] لا `_RemoteModule` sys.modules mutation.
- [ ] Config migration backup + recovery works.
- [ ] First-run cannot create insecure plaintext config (token must be encrypted on save).

### 20.7 Local / shared boundary

- [ ] Local setting not written to shared store.
- [ ] Shared setting not written to local file.
- [ ] Per-machine settings (theme، startup preference، sentry salt) stay local.
- [ ] Per-deployment settings (thresholds، notification policy) stay shared.

---

## 21. Open Questions

| Question | Why not decidable now | What evidence resolves it | Blocks implementation? | Owner |
|----------|----------------------|---------------------------|------------------------|-------|
| **Exact OS credential backend for cross-platform** | Initial scope = Windows. Cross-platform target deferred to deployment story (Manifest §7). | Cross-platform deployment requirement from Operations / Lifecycle. | No (Windows-only initial). | Operations + Lifecycle. |
| **Whether standalone remains first-class future mode** | Layer Map declares 3 modes (standalone / server / client). Standalone may simplify into "single-user server mode" or remain distinct. | UX research + deployment surveys. | No (default = first-class، can simplify later). | Product / UX. |
| **Whether per-user identity is local-only or server-authenticated** | Current = single-user-per-machine. Multi-user-per-machine NOT current scope. | Multi-user UX requirement. | No (initial scope = single-user). | Product. |
| **Whether secrets need enterprise vault integration (HashiCorp / AWS Secrets Manager)** | Scope = desktop deployment, not enterprise multi-tenant. | Enterprise customer requirements. | No (deferred). | Operations. |
| **Typed config framework choice (Pydantic v2 / dataclass + custom validation / attrs)** | Architecture Rules §8.2 forbids framework choice without behavioral necessity. Decision deferred to implementation blueprint. | Implementation phase trial / prototyping. | No (architecture-level decision unaffected). | Implementation team. |
| **Config migration tooling (Alembic-style / custom runner)** | Decision similar to Database migration tool. May share Alembic infrastructure or use lightweight tool. | Implementation phase. | No (architecture-level OK). | Implementation team. |
| **Cross-process config change propagation (event_bus reliability)** | Multi-client event delivery semantics not fully specified. Manifest §4.11 leaves Eventing horizontal. | Eventing layer design (TBD). | Yes (شَكل الـ propagation يُؤَثِّر على Configuration consumer subscription). | Eventing primitive design. |
| **Schema version migration sequencing across config sources (local + DB + secrets)** | Three storage backends, three potential schemas. Migration ordering must preserve consistency. | Migration playbook design. | No (architecture defines requirement, playbook specifies sequencing). | Migration team. |

---

## 22. Closure

### 22.1 Ready for review

`00_configuration_identity_future_architecture.md` = جاهز للمُراجَعَة.

الملف:
- ✅ يَتَّخِذ ownership decisions strong مع justification.
- ✅ يَلتَزِم بـ Manifest + Architecture Rules + Database/future approved baseline.
- ✅ يَحُلّ 5 من 6 ownership ambiguities من `current/19 §3` (secret_store، settings_db، path_safety، messages، startup_manager + ACTIVE_SCOPE).
- ✅ يَفصِل بين guarantee و implementation لكل decision.
- ✅ كل decision له risk + acceptance test.
- ✅ open questions كُلّها مع reason + resolution path + ownership.

### 22.2 Decisions made

- typed config model (framework deferred).
- single SettingsDefinitionRegistry.
- strict local/shared/secret boundary.
- OS credential store + encrypted fallback + plaintext PROHIBITED for required.
- explicit IdentityContext parameter.
- declarative RoleProfile.
- DatabaseConfig injection (per Database/future).
- schema_version + migration with backup.
- synchronous cache invalidation + generation counter.

### 22.3 What remains open

- Cross-platform OS credential backend.
- Standalone first-class status (default = yes, may simplify).
- Per-user identity model (default = single-user).
- Enterprise vault integration (deferred).
- Typed config framework (Pydantic / dataclass / attrs).
- Migration tooling.
- Cross-process event propagation.
- Multi-source migration sequencing.

### 22.4 Next step

After approval:
1. **Implementation blueprint** for Configuration & Identity (analogous to `02_database/future/01`):
   - typed config framework choice.
   - migration tool choice.
   - SecretProvider backend implementation.
   - Storage Repository contracts.
   - Settings UI integration patterns.
   - Test strategy.
2. **Cross-layer review with Eventing primitive design** (Manifest §4.11) for cache invalidation + change propagation.

### 22.5 Other layers to consult before implementation

- **Eventing primitive design** (cross-process config change propagation).
- **Lifecycle/future** (boot sequence + injection orchestration).
- **Communication/future** (token retrieval contract، middleware boundary).
- **UI/future** (settings dialog + first-run wizard architecture).

### 22.6 Confirmation

- ✅ no application code modified.
- ✅ no `current/` reports modified.
- ✅ no `02_database/future` files modified.
- ✅ no governance files modified.
- ✅ exactly one file created: `layers/06_configuration_and_identity/future/00_configuration_identity_future_architecture.md`.
- ✅ no implementation written (no migration script، no settings UI design، no secrets script).

---

> **`06_configuration_and_identity/future/00_configuration_identity_future_architecture.md`** = ownership + contracts + boundaries + behavioral guarantees + acceptance criteria.
>
> **يَنتَظِر اعتِماد المُستَخدِم قَبل بَدء implementation blueprint.**

---

## Batch 13 — Configuration F-008 Marker Namespace Cleanup Resolution Notes (F-026)

**Status**: Resolved by Batch 13 on 2026-05-06.

**Files modified**:
- `layers/06_configuration_and_identity/future/00_configuration_identity_future_architecture.md` — 4 sentry-side `F-008` references migrated to canonical `CFG-SEC-01` (lines 212, 296, 1022, 1049).
- `layers/06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md` — 1 atomic-write `F-008` reference migrated to canonical `CFG-LS-01` (line 488).
- `layers/00_cross_reference_audit.md` — Batch 13 status section.
- `audit/batch_13_closure.md` — closure report.

**Finding addressed**: **F-026** — F-008 marker overload inside Configuration future. Same `F-008` marker referenced **two different invariants** in Configuration future:
- 4 sentry-side mentions: "Sentry user salt per-install entropy" (security/redaction invariant).
- 1 atomic-write mention: "atomic local_settings set() lock" (concurrency invariant).

A worker reading "F-008 invariant preserved" could not tell which invariant was meant. Per Manifest §8 marker namespace convention, each layer uses prefixed markers (`CFG-NN`, `LCH-NN`, `LOG-NN`, etc.) to avoid the cross-layer overload that affected `F-008` historically.

**Resolution**:

**`CFG-SEC-01` (sentry user salt per-install entropy invariant)** — applies to 4 sites:
- §6.1 line 212 — sentry user salt public-literal (audit fix) — must NOT regress.
- §6 ownership table line 296 — Logging consumer of Sentry user salt per-install entropy.
- §13.4 sensitive data table line 1022 — secret per-machine, per-install.
- §14.x bullet line 1049 — per-install entropy (Sentry user salt).

Rationale: Manifest §8.2 prefix `CFG-NN` = Configuration & Identity. Sub-namespace `SEC` indicates security/secret-related invariant within Configuration's ownership of `secret_store` (per Manifest §4.4 — Configuration owns `SecretProvider`).

**`CFG-LS-01` (atomic local_settings write invariant)** — applies to 1 site:
- Blueprint §6.1 line 488 — atomic write strategy (`tmp` → fsync → `os.replace()` + `RLock`).

Rationale: Manifest §8.2 prefix `CFG-NN` = Configuration & Identity. Sub-namespace `LS` indicates local_settings storage. Current code reference: `utils/local_settings.py:F-008` documents the atomic `set()` lock invariant — the canonical `CFG-LS-01` future marker references this current code line for traceability.

**Why two distinct markers (not one)**: the two invariants protect different concerns:
- `CFG-SEC-01` = redaction / security (preventing dictionary-recovery attacks via per-install salt).
- `CFG-LS-01` = concurrency (preventing read-modify-write race in atomic JSON file writes).
Conflating them with one `F-008` marker meant a regression in either could be misattributed to the other. The split aligns Configuration future's marker namespace with Manifest §8.

**Verification (greps post-edit)**:
- `grep -n "F-008" layers/06_configuration_and_identity/future/*.md` → 5 matches, **all in inline reconciliation comments** ("renamed from legacy `F-008`") or **current-code references** (Blueprint §6.1 cites `utils/local_settings.py:F-008` for traceability). Zero ambiguous standalone `F-008` references.
- `grep -n "CFG-SEC-01" layers/06_configuration_and_identity/future/*.md` → 4 canonical references in active sections.
- `grep -n "CFG-LS-01" layers/06_configuration_and_identity/future/*.md` → 1 canonical reference + table entry.

**Cross-reference for Manifest §8 alignment**:
- `CFG-SEC-01` invariant content matches Manifest §8.2 prefix table (`CFG-NN` Configuration & Identity).
- `CFG-LS-01` invariant content matches Manifest §8.2 prefix table.
- Both new markers obey Manifest §8.3 rule "One marker per fix — لا تَكرار".
- Historical `F-008` markers in `current/` files NOT modified (per Manifest §8.4 — historical markers preserved for archaeology).

**Cross-layer alignment status post Batch 13**:
- Configuration arch + blueprint ✅ canonical post-Batch 13 (no F-008 ambiguity).
- Logging future (which independently mapped its own historical `F-008` uses to `LOG-INV-09` / `LOG-SENT-05` / `LOG-DIAG-03` per Batch 11) ✅ aligned. Cross-layer F-008 cleanup now complete in Configuration + Logging.
- Other historical `F-008` uses (Database `database.py` location) remain in `current/` only (per Manifest §8.4) — `current/02_database/...` historical markers preserved unchanged.

**Residual risk**: none for Batch 13 scope. Configuration future no longer has marker ambiguity. AI implementation can reference `CFG-SEC-01` and `CFG-LS-01` unambiguously.

---

**End of Batch 13 — Configuration F-008 Marker Namespace Cleanup Resolution Notes (F-026).**
