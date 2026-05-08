# Phase 2 — Evidence Log

> **Purpose**: ما قُرِئ من Configuration future + Manifest + baselines قبل التَنفيذ.
> **القاعِدَة**: لا قَرار بدون citation. لا تَنفيذ بدون evidence.
> **التاريخ**: 2026-05-07.

---

## 1. Source Files Read (Full)

### 1.1 Configuration & Identity Architecture (`layers/06_configuration_and_identity/future/00_*.md`, 1635 lines)

| Section | Lines | What it contains |
|---------|-------|------------------|
| §1 Purpose | 9-33 | Layer scope; consumes Manifest §4.4/4.5/4.7/4.8/4.12 + Database boundary |
| §2 Current Lessons | 34-220 | 11 current files (app_config.py, local_settings.py, settings_db.py, secret_store.py, app_state.py, etc.); 14 lessons; 17 strengths to preserve; 18 weaknesses to remove |
| §3 Future Responsibility | 222-258 | 18 things Configuration owns; ownership of contract not all callsites |
| §4 Out of Scope | 260-286 | 14 things Configuration does NOT own (Database storage, UI rendering, Communication transport, BL decisions, etc.) |
| §5 Ownership Decisions Table | 288-315 | 20 ownership decisions; per-row Owner / Consumers / Future decision / Risk / Acceptance |
| §6.1 Typed configuration model | 320-368 | Typed schema + validation at load + write + read + framework deferred (resolved in Blueprint §4) |
| §6.2 Config storage format | 370-398 | Strict ownership split: local file / DB-backed / OS credential store |
| §6.3 Secrets storage | 400-452 | OS credential store + encrypted fallback + plaintext PROHIBITED for required |
| §6.4 IdentityContext + AuditContext (Batch 7 canonical) | 454-549 | Full canonical shape (actor / actor_kind / scope / ip / request_id / correlation_id / role / token_id / source); ContextVar discipline; boundary adapters |
| §6.5 Role / profile model | 551-577 | Declarative `RoleProfile` registry; first-class server/client/standalone |
| §7 Configuration Contracts | 580-739 | 7 Protocols: ConfigProvider / SettingsDefinitionRegistry / SecretProvider / IdentityContextProvider / ScopeProvider / ConfigMigrationContract |
| §7.1 ConfigProvider | 585-625 | Typed outputs incl. `DatePolicy` (Batch 7 / RCG-004 / F-018) + `ReadinessGateConfig` (Batch 7 / Batch 3) |
| §7.2 SettingsDefinitionRegistry | 627-651 | Schema fields per setting; required first-impl coverage (date.* + readiness.*) |
| §7.3 SecretProvider | 653-674 | get/set/rotate/delete/exists; backend opaque to consumer |
| §7.4 IdentityContextProvider + AuditContext | 676-699 | Owns IdentityContext + AuditContext typed dataclasses + ActorKind + IdentitySource enums |
| §7.5 ScopeProvider | 701-718 | Active scope per process + allowed scopes from Registry |
| §7.6 ConfigMigrationContract | 720-738 | `current_schema_version()` + `apply_migrations` + backup + rollback |
| §8 Database Boundary Contract | 740-839 | DatabaseConfig produced by Configuration + injected at Lifecycle boot; Database does NOT import Configuration modules |
| §9 Communication Boundary Contract | 842-911 | Server URL / cert fingerprint / token / pairing / role / scope / IP / token rotation event |
| §10 UI Boundary Contract | 913-957 | UI receives `SettingsPolicy`; UI does NOT own setting meaning / defaults / ranges |
| §11 Services & Jobs Boundary | 959-997 | Services receive `ServicesConfig`; SYSTEM IdentityContext via Lifecycle |
| §12 Local vs Shared Strategy | 999-1039 | Per-setting categorization table; boundary enforced via Registry-declared ownership |
| §13 Secrets Architecture | 1041-1140 | What counts as secret; storage tiers; encryption; rotation; backup; machine transfer; logging redaction |
| §14 Identity / Scope Architecture | 1142-1213 | Actor / ActorKind / scope / RPC vs SYSTEM identity / fail-closed scope behavior |
| §15 Configuration Loading Flow | 1217-1300 | 10-step boot flow: load_local_machine_config → determine_role → load_secrets → validate_full_schema → construct_typed_objects → inject_database_config → ... |
| §16 Cache Invalidation | 1305-1365 | Sync post-write hook + generation counters + Eventing secondary (cross-process) |
| §17 Anti-patterns Avoided | 1369-1389 | 16 anti-patterns from current code |
| §18 Required Behavioral Guarantees | 1392-1410 | 16 behavioral invariants with acceptance criteria |
| §19 Technology Decision Summary | 1414-1428 | 9 decisions table |
| §20 Acceptance Criteria | 1431-1488 | 7 categories: boot-time / cross-layer / settings / secrets / identity / first-run / local-shared |
| §21 Open Questions | 1491-1503 | 8 open questions; only Eventing cross-process blocks; rest are NOT blocking |
| §22 Closure | 1505-1576 | Architecture ready for review; decisions made; what remains open |
| Batch 13 Resolution Notes | 1579-1635 | F-026 marker namespace cleanup: F-008 → CFG-SEC-01 (sentry) + CFG-LS-01 (atomic local_settings) |

### 1.2 Configuration & Identity Implementation Blueprint (`layers/06_configuration_and_identity/future/01_*.md`, 2367 lines)

| Section | Lines | What it contains |
|---------|-------|------------------|
| §1 Purpose | 8-41 | Bridge between architecture + coding |
| §2 Approved Architecture Inputs | 43-67 | 12 architecture decisions inherited |
| §3 Implementation Principles (3.1-3.17) | 71-156 | 17 principles incl. "no raw dict access", "no duplicated defaults", "no direct config file writes outside Configuration", "no plaintext fallback for required secrets" |
| §4 Recommended Typed Config Stack | 159-233 | **Pydantic v2 + SecretStr + Field constraints** — the framework decision (deferred at architecture level, resolved here) |
| §5 SettingsDefinitionRegistry | 236-471 | Conceptual SettingDefinition shape + Registry organization + adding/removing/renaming settings + DB CHECK generation; **§5.10 first-impl entries** with explicit DatePolicy + ReadinessGateConfig keys |
| §5.10.1 DatePolicy entries | 332-414 | 5 SettingDefinition entries: `date.format_priority` / `date.excel_epoch_base` (canonical `1899-12-30` per BL §8.8) / `date.locale_months` / `date.two_digit_year_cutoff` (default 2069) / `date.input_prefixes` (default `("Due:", "NEW DEADLINE:", "Renewal Date:")` per BL §8.4a) |
| §5.10.2 ReadinessGateConfig entries | 416-468 | 3 SettingDefinition entries: `readiness.retry_after_starting_seconds` (default 5) / `readiness.retry_after_stopping_seconds` (default 30) / `readiness.retry_after_not_ready_seconds` (default 30); zero FORBIDDEN |
| §5.10.3 IdentityContext / AuditContext (note) | 470-473 | NOT SettingDefinition (per-request, not configuration); declared in §8 + §8a |
| §6 Config Storage Blueprint | 476-624 | §6.1 LocalMachineConfig store (JSON + atomic write + CFG-LS-01); §6.2 Shared Settings Store (Database-backed); §6.3 Secret Store (DPAPI/Fernet/plaintext-prohibited); §6.4 Storage Router |
| §6.1 LocalMachineConfig | 478-524 | Storage format (JSON), atomic write (tmp + fsync + os.replace + RLock), backup, schema version, fields ALLOWED/FORBIDDEN |
| §6.4 Storage Router routing | 591-624 | `ConfigWriteAPI.set(key, value)` validates + routes by ownership |
| §7 SecretProvider Blueprint | 627-757 | 18 sections: key naming + classification + backend priority + DPAPI + Fernet + plaintext prohibition + entropy + cache integrity + legacy migration + token rotation + DB password + pairing token + secret masking + logging redaction + UI display + machine transfer + recovery + acceptance |
| §8 IdentityContext (canonical) | 760-911 | Pydantic frozen=True with 8 fields (actor / actor_kind / scope / ip / request_id / correlation_id / role / token_id / source); ContextVar discipline (only at Communication boundary); construction by Communication + Lifecycle (SYSTEM identity); propagation to Application Services + Database |
| §8a AuditContext (canonical) | 913-986 | Subset of IdentityContext (actor / actor_kind / ip / scope / correlation_id / request_id); ONLY allowed constructor = `AuditContext.from_identity(identity_ctx, operation=...)`; Database receives explicit `audit_ctx` parameter; fail-closed missing |
| §9 RoleProfile Blueprint | 988-1117 | RoleProfile structure + Standalone / Server / Client profiles + required settings per role + path policy + startup / communication / database behavior |
| §10 DatabaseConfig Injection | 1119-1207 | DatabaseConfig structure (host/port/database/user/password:SecretStr/pool_size/timeouts); password resolved via SecretProvider; Database receives via `database.initialize(config)` |
| §11 CommunicationConfig / Token | 1209-1308 | CommunicationConfig structure + server URL + role + tls_required (F-26 default True) + fingerprint + bearer_token + pairing token + token rotation (F-14 cache clear) |
| §11a ReadinessGateConfig | 1311-1394 | Typed view with 3 fields verbatim from Communication §24a.3; defaults `5/30/30`; ownership boundary table; consumer pattern for Communication ReadinessGateMiddleware |
| §12 UI Settings Boundary | 1397-1481 | SettingsPolicy + ConfigWriteAPI; UI receives metadata from Registry; typed validation errors |
| §13 Services Config Boundary | 1486-1538 | ImportConfig / BackupConfig / SchedulerConfig / NotificationConfig; SYSTEM IdentityContext for jobs |
| §14 First-Run Blueprint | 1541-1628 | First-run detection / role selection / required fields / secret generation / atomic save / no late-wizard restart / cancel / partial recovery |
| §15 Config Migration Blueprint | 1632-1727 | config_schema_version + forward-only + backup-before-migrate + renamed/removed/new-required keys + secret migration + old config migration |
| §16 Cache Invalidation Blueprint | 1731-1842 | Immediate-apply vs restart-required + generation counters + sync post-write hook + cross-process Eventing dependency (BLOCKED until Eventing); §16.6-§16.8 cross-process scope |
| §17 Path Safety / Messages / Startup Split | 1846-1900 | path_safety NOT Configuration-owned (Shared Foundation); messages NOT Configuration-owned (UI/i18n); startup_manager SPLIT |
| §18 Error / Failure / Recovery | 1903-1947 | Per-failure-mode behavior table (16 rows) + fail-closed default + logging integration + user-visible error path + recovery paths |
| §19 Testing Blueprint | 1950-1990 | 19 test guarantees + 7 test categories + test infra prerequisites |
| §20 Build Sequencing | 1993-2041 | 15-step order + dependencies + forbidden orderings (per §20.3) |
| §21 Forbidden Implementation Patterns | 2044-2068 | 19 patterns CI-detected (e.g., `app_config.get()` outside Configuration; UI writing config files directly; etc.) |
| §22 Decisions Made | 2071-2091 | 17 implementation decisions (Pydantic v2; Single Registry; JSON local store; DPAPI primary + Fernet fallback + plaintext-prohibited; explicit IdentityContext; declarative RoleProfile; etc.) |
| §23 Open Questions | 2094-2107 | 10 open questions; Eventing cross-process is the only blocker; rest are NOT blocking |
| Review Notes | 2113-2172 | Note 1: Pydantic v2 dependency; Note 2: Eventing dependency; Note 3: Single-process boundary; Note 4: Do not weaken approved decisions |
| §24 Closure | 2175-2243 | Decisions ready for coding after approval; what's BLOCKED until Eventing |
| Batch 7 Resolution Notes | 2245-2367 | DatePolicy.input_prefixes + IdentityContext/AuditContext rename + ReadinessGateConfig — the 3 Batch 7 follow-ups closed |

### 1.3 Manifest (`layers/00_FUTURE_OWNERSHIP_MANIFEST.md`)

Read sections:
- **§4.4 secret_store** (lines 163-176): Configuration owns SecretProvider contract; Communication consumes via injection. **Confirmed by Batch 7**. F-004 entropy lock + F-27 per-install entropy + plaintext-PROHIBITED for required secrets all preserved. Per Batch 15 Conservative Sweep.
- **§4.5 settings_db** (lines 179-191): SPLIT — Configuration owns `SettingsDefinitionRegistry` (key namespace + DEFAULTS + ranges + ownership); Database owns `SettingsStorageRepository` storage adapter. **Confirmed by Batch 6.5 + Batch 7**. ME-3 manual sync eliminated. Generation counter + post-commit hook (`register_post_commit_hook` per Batch 2 / F-012) preserved.
- **§4.7 messages** (lines 207-218): UI/i18n owns; Configuration raises typed exceptions with `error.code`, never raw Arabic strings. **Confirmed Batch 4 / RCG-002 / F-010**. UI maps via catalog.
- **§4.8 startup_manager** (lines 221-231): SPLIT — Lifecycle owns OS Registry HKCU\Run write/read; Configuration owns startup preference storage; UI owns toggle. **Confirmed Batch 9** — Lifecycle Crosswalk §29.5 maps to Phase 0 SingleInstanceLockComponent (Lifecycle); Configuration owns `StartupPreference` per LocalMachineConfig Store §6.1.
- **§4.12 app_state ContextVars** (lines 277-288): Per-concern split (Batch 7 + 8 + 10 + 12):
  - Configuration owns canonical `IdentityContext(actor, actor_kind, scope, ip, request_id, correlation_id, source)` + `AuditContext.from_identity(...)` per Architecture §6.4 + §7.4 (Batch 7).
  - Services owns import slot + WorkerPool + CancelToken (Phase 1 Cross-Cutting + Phase 6 Services).
  - UI owns pause notifications counter via Notification ownership.
  - Communication writes ContextVars at request boundary + constructs explicit IdentityContext (Batch 10).
  - Database consumes explicit `AuditContext` parameter (NOT ContextVars) per Database §12.1.8 + Blueprint §6.5 (Batch 2 / F-013).
  - ContextVar reads in deeper layers FORBIDDEN per Configuration §6.4.4.

### 1.4 Baselines

- **B6 Pydantic** (`reports/decisions/baseline/B6_pydantic.md`): `pydantic >= 2.9, <3.0`. Forbidden: v1 patterns (`@validator`, `@root_validator`, `class Config:`); `from pydantic.v1`; `from pydantic import BaseSettings`. Required features: BaseModel, Field, field_validator, model_validator, SecretStr, model_config = ConfigDict, model_dump, frozen=True, TypeAdapter, ValidationError, schema_version: int.
- **B7 pydantic-settings** (`reports/decisions/baseline/B7_pydantic_settings.md`): `pydantic-settings >= 2.5, <3.0`. Use `BaseSettings` ONLY for environment-driven config (server-side env vars, .env files). Business config = regular `BaseModel`.
- **F14 pywin32** (`reports/decisions/baseline/F14_pywin32.md`): `pywin32 >= 306, <400` Windows-only. DPAPI access via `win32crypt.CryptProtectData` / `CryptUnprotectData`. **Forbidden**: Windows Service implementation; `pywin32` import in cross-platform paths (must be guarded by `if sys.platform == 'win32':`). Linux/Mac fallback: Fernet (Tier 2) primary.
- **F15 cryptography** (`reports/decisions/baseline/F15_cryptography.md`): `cryptography >= 42, <50`. Required: Fernet (AES-128-CBC + HMAC-SHA256), scrypt KDF, x509 cert parsing, hashes.SHA256. Forbidden: MD5/SHA-1 for security; DES/3DES/RC4 legacy ciphers; custom cryptographic primitives.

---

## 2. Key Invariants Captured

### 2.1 Configuration & Identity Invariants

| ID | Invariant | Source |
|----|-----------|--------|
| **CFG-LS-01** | Atomic `set()` lock — concurrent set() calls serialized via `_lock` wrapping read-modify-write | Blueprint §6.1 line 488 (renamed from F-008 per Batch 13 / F-026) |
| **CFG-SEC-01** | Sentry user salt per-install entropy invariant — 256-bit per-install salt MUST replace any public-literal default | Architecture §2.15 (renamed from F-008 per Batch 13 / F-026) |
| **F-002** | Fail-closed validation — silent fallback to standalone forbidden | Architecture §2.15 |
| **F-26** | `tls_required` default True (no silent HTTP downgrade) | Architecture §2.15 + Blueprint §11.4 |
| **F-29** | Atomic update_atomic — concurrent writes do not corrupt config | Architecture §2.15 + Blueprint §3.13 |
| **F-004** | Entropy lock invariant — CRITICAL, DO NOT loosen (tripwire-protected) | Architecture §2.3 + Blueprint §7.7 |
| **F-27** | Per-install entropy 32-byte | Architecture §2.3 + Blueprint §7.7 |
| **F-027** | SHA-256 cache integrity check | Architecture §2.3 + Blueprint §7.8 |
| **F-14** | Token rotation invalidates cache atomically (Communication subscriber) | Architecture §2.12 + Blueprint §11.9 |
| **MAIN-14** | Plaintext token validation post-decrypt (≥ 32 chars) | Architecture §2.12 |
| **MAIN-11** | (RETIRED) late-wizard restart — `_RemoteModule` sys.modules monkey-patch is anti-pattern | Architecture §6 row 16 + Blueprint §14.8 |
| **F-003** | Missing X-Caller-Scope on RPC → 400 fail-closed | Architecture §14.6 + Blueprint §8.13 |
| **R7-1** | ContextVar per-request scope (RPC isolation) — only at Communication middleware | Architecture §6.4.4 |
| **CFG-01** | Atomic encrypt failure raises (no plaintext fallback for required secret) | Architecture §2.15 + Blueprint §3.6 |

### 2.2 IdentityContext Canonical Shape (Batch 7)

| Field | Type | Constraints |
|-------|------|-------------|
| `actor` | `str` | required, sanitized, 1-256 chars (renamed from `user` per Batch 7 / Database §12.1.8) |
| `actor_kind` | `ActorKind` enum | required, enum: USER / SYSTEM / SCHEDULER / RPC_CALLER / API_TOKEN |
| `scope` | `str` | required, validated against `RoleProfile.allowed_scopes`; `'*'` allowed only via explicit caller intent |
| `ip` | `str \| None` | IPv4/IPv6 string; None for non-RPC paths (local UI / scheduler / SYSTEM) |
| `request_id` | `str` | required (RPC: from header; SYSTEM: `system:<job-name>:<run-id>`) |
| `correlation_id` | `str` | required (cross-process tracing; defaults to request_id at boundary unless upstream correlation exists) |
| `role` | `Role` enum | matches active RoleProfile (standalone / server / client) |
| `token_id` | `str \| None` | optional; token registry ID for audit attribution; None for SYSTEM |
| `source` | `IdentitySource \| None` | optional; rpc / local_ui / system / scheduler / maintenance |

### 2.3 AuditContext Canonical Shape (subset of IdentityContext)

| Field | Type | Notes |
|-------|------|-------|
| `actor` | `str` | same as IdentityContext.actor |
| `actor_kind` | `ActorKind` | same enum |
| `ip` | `str \| None` | same |
| `scope` | `str` | same |
| `correlation_id` | `str` | required (carried verbatim from IdentityContext) |
| `request_id` | `str` | required (carried verbatim) |

**Constructor**: ONLY `AuditContext.from_identity(identity_ctx, operation: str) -> AuditContext`. Forbidden constructors per Database §12.1.8 + RCG-003 / F-013:
- ❌ `AuditContext.from_communication_context()` (REMOVED).
- ❌ `AuditContext.from_context_var()` (REMOVED).
- ❌ Direct construction inside Database / Repository code.
- ❌ Best-effort / silent-default `AuditContext(actor='User', ip=None, ...)` fabrication.

### 2.4 SecretProvider Backend Tiers (per Blueprint §6.3 + §7.3)

1. **Tier 1 — DPAPI** (Windows): pywin32 `win32crypt.CryptProtectData` / `CryptUnprotectData`. Self-describing prefix: `dpapi:`. Per-install entropy (F-27 / 32-byte). Cache integrity (F-027 / SHA-256). F-004 entropy lock invariant CRITICAL.
2. **Tier 2 — Fernet** (cross-platform fallback): cryptography Fernet (AES-128-CBC + HMAC-SHA256) + scrypt KDF (`N=2^14, r=8, p=1, dklen=32`). Self-describing prefix: `fernet:`. Per-install entropy used as scrypt salt.
3. **Tier 3 — Plaintext PROHIBITED for required secrets**. Dev override only: `TRADEM_ALLOW_PLAINTEXT_SECRETS=1` env var + non-frozen build + non-required + audit log. Frozen build always rejects.

### 2.5 11 Architecture / 17 Implementation Principles → Phase 2 enforcement

#### Implementation Principles (Blueprint §3.1-§3.17)

1. **§3.1**: No raw dict access outside Configuration internals.
2. **§3.2**: No duplicated defaults.
3. **§3.3**: No duplicated validation ranges.
4. **§3.4**: No direct config file writes outside Configuration.
5. **§3.5**: No direct secret access outside SecretProvider.
6. **§3.6**: No plaintext fallback for required secrets.
7. **§3.7**: No hidden global active scope.
8. **§3.8**: No ContextVar reads outside boundary adapters.
9. **§3.9**: No Database importing Configuration modules.
10. **§3.10**: No UI writing settings directly.
11. **§3.11**: No Services reading raw config files.
12. **§3.12**: Every config write validated before persistence.
13. **§3.13**: Every config write atomic (CFG-LS-01).
14. **§3.14**: Every setting has owner (`local`/`shared`/`secret`) and storage classification.
15. **§3.15**: Every secret masked in logs / UI.
16. **§3.16**: Every config migration backs up first.
17. **§3.17**: Every invariant has a test (no comment-only enforcement).

---

## 3. Cross-Layer Dependencies (Phase 2 reads from / produces for)

### 3.1 Reads from (Phase 1 Cross-Cutting)

- `EventPublisher` Protocol (cache invalidation: publish `settings.changed` post-commit).
- `EventNames.SETTINGS_CHANGED` constant.
- `CrossCuttingError` typed exception base.
- `OperationCancelledError` (consumed for cancel tokens during long config operations).
- `Result[T, E]` (optional — for `ConfigWriteAPI` results).
- `CorrelationContext` (used inside `IdentityContext` correlation propagation).

### 3.2 Produces for downstream phases

| Consumer | Phase | What |
|----------|-------|------|
| Database (Phase 4) | 4 | Receives `DatabaseConfig` (frozen Pydantic + SecretStr password) at `database.initialize(...)`. NOT importable — must be injected. |
| Services & Jobs (Phase 6) | 6 | Receives `ImportConfig` / `BackupConfig` / `SchedulerConfig` / `NotificationConfig` per service init. Consumes `SecretProvider` for token verification. Constructs SYSTEM `IdentityContext` via `IdentityContext.from_system(scope, job_name, run_id)`. |
| Communication (Phase 7) | 7 | Receives `CommunicationConfig` + `ReadinessGateConfig` at boot. Consumes `SecretProvider.get('auth.bearer_token')`. Subscribes to token-rotation event for cache clear (F-14). Receives `IdentityContext` per request boundary. |
| UI (Phase 8) | 8 | Receives `SettingsPolicy` (read-only for masked secrets) + `ConfigWriteAPI` for typed write operations. Renders forms based on Registry metadata. |
| Lifecycle (Phase 9) | 9 | Composes all of the above. Constructs `IdentityContext.from_system(...)` for boot-phase / DR-drill jobs. Reads `StartupPreference` and applies HKCU\Run Registry write. Loads `RoleProfile` and validates required settings + secrets per role. |

---

## 4. What Phase 2 Will NOT Do

### 4.1 Excluded by architecture / Manifest amendments
- `path_safety` primitives — Manifest §4.6 (Shared Foundation / File Safety) at `Code/utils/file_safety/`, NOT inside Configuration. Phase 2 may CONSUME (when File Safety lands in a later phase).
- `messages` Arabic catalog — Manifest §4.7 (UI/i18n). Phase 2 raises typed exceptions only.
- OS Registry HKCU\Run write — Manifest §4.8 split: Configuration owns `StartupPreference` data; Lifecycle Phase 9 executes Registry write.
- Database storage adapter — Manifest §4.5 split: Configuration owns Registry; Database Phase 4 owns `SettingsStorageRepository`.

### 4.2 Deferred to consumer phases (per Blueprint §20.1 step ordering)
- Step 7 wiring → Phase 4 (Database boot consumes `DatabaseConfig`).
- Step 8 concrete → Phase 4 (Database).
- Step 10 wiring → Phase 8 (UI compose).
- Step 11 wiring → Phase 7 (Communication).
- Step 12 wiring → Phase 6 (Services).

### 4.3 Cross-process invalidation (BLOCKED per Blueprint §16.6-§16.8)
- Server → client cache invalidation requires Communication SSE (Phase 7).
- Multi-client token rotation propagation requires Eventing cross-process bridge (Phase 7).
- Phase 2 ships **single-process invalidation only** (synchronous post-write hooks + generation counters).

---

## 5. Coding-Time Dependencies Verified

| Phase 2 needs | From | Status |
|---------------|------|--------|
| Python 3.13 | Phase 0 | ✅ |
| Pydantic v2 ≥ 2.9 + pydantic-settings ≥ 2.5 | Phase 0 (B6 + B7 baseline) | ✅ pinned in `pyproject.toml` |
| pywin32 ≥ 306 (Windows-only) | Phase 0 (F14 baseline) | ✅ pinned (with sys_platform marker) |
| cryptography ≥ 42 | Phase 0 (F15 baseline) | ✅ pinned |
| Phase 1 Cross-Cutting (`EventPublisher` Protocol + `CrossCuttingError`) | Phase 1 | ✅ COMPLETED CLEAN |
| ruff + ruff-format + mypy strict + pytest + pre-commit | Phase 0 | ✅ all green |
| Empty `src/configuration/` package skeleton | Phase 0 | ✅ |

---

> **التاريخ**: 2026-05-07.
> **القاعِدَة**: كل قَرار في `02_decisions_log.md` يُشير إلى evidence في هذا الملف.
