# Phase 2 — Configuration & Identity

> Source: `06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md §20.1` — 15 steps.

---

## 1. Goal

كِتابَة Configuration foundation: typed Settings Registry + SecretProvider + IdentityContext + RoleProfile + Cache invalidation.

> **Phase 2 يُنَفِّذ steps 1-6 (foundation) + step 13 (Cache invalidation needs Eventing من Phase 1)**. Steps 7-12 + 14-15 = cross-phase (تَنتَهي عبر Phases 4, 6, 7).

---

## 2. Source Citation

- **Primary**: `06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md §20.1` (lines 1995-2011) — 15 steps.
- **Architecture**: `06_configuration_and_identity/future/00_configuration_identity_future_architecture.md` — full architecture.
- **Manifest**: §4.4 (secret_store), §4.5 (settings_db), §4.7 (messages → UI), §4.8 (startup_manager), §4.12 (app_state ContextVars).
- **Baselines**: `decisions/baseline/B6_pydantic.md` + `B7_pydantic_settings.md` + `F14_pywin32.md` + `F15_cryptography.md`.

---

## 3. Coding-Time Dependencies

**Phase 1**.

> Configuration step 13 (Cache invalidation) يَستَخدِم `EventPublisher` Protocol من Cross-Cutting Phase 1. Foundation steps 1-6 لا تَحتاج Phase 1 strictly، لكن project ordering يَجعَلها بَعد Phase 1 لِتَجَنُّب switching context.

---

## 4. Deliverables

| Component | File | Source Step |
|-----------|------|-------------|
| Settings Definition Registry | `src/configuration/registry/settings_registry.py` | Step 1 |
| Typed config models (DatabaseConfig, CommunicationConfig, LocalMachineConfig) | `src/configuration/models/*.py` | Step 2 |
| LocalMachineConfig store (atomic write + JSON backend) | `src/configuration/stores/local_machine_config.py` | Step 3 |
| SecretProvider (DPAPI primary + Fernet fallback) | `src/configuration/secrets/secret_provider.py` | Step 4 |
| RoleProfile registry | `src/configuration/role/role_profile.py` | Step 5 |
| IdentityContext (frozen Pydantic + provider) | `src/configuration/identity/identity_context.py` | Step 6 |
| **DatabaseConfig injection contract** (DTO) | `src/configuration/contracts/database_config_contract.py` | Step 7 (DTO فقط؛ wiring في Phase 4) |
| **SettingsStorageRepository contract** (Protocol) | `src/configuration/contracts/settings_storage_contract.py` | Step 8 (Protocol فقط؛ implementation في Phase 4 Database) |
| Config migration framework (forward-only + backup) | `src/configuration/migration/migrator.py` | Step 9 |
| **UI boundary adapter contract** (Protocol) | `src/configuration/contracts/settings_policy_contract.py` | Step 10 (Protocol فقط؛ UI consumes في Phase 8) |
| **Communication token integration contract** (Protocol) | `src/configuration/contracts/token_provider_contract.py` | Step 11 (Protocol؛ Communication consumes في Phase 7) |
| **Services config injection contract** (Protocol) | `src/configuration/contracts/services_config_contract.py` | Step 12 (Protocol؛ Services consumes في Phase 6) |
| Cache invalidation (synchronous post-write hooks + generation counters) | `src/configuration/registry/cache_invalidator.py` | Step 13 |
| First-run flow integration (no late-wizard restart) | `src/configuration/firstrun/first_run_flow.py` | Step 14 |
| Tests + static checks | `tests/configuration/*` | Step 15 |

> **CRITICAL**: Steps 7, 8, 10, 11, 12 = **Protocol/contract definitions في Phase 2**. Concrete implementations في Phases 4 (Database), 6 (Services), 7 (Communication), 8 (UI).

---

## 5. Steps

per `06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md §20.1`:

| Step | Component | Source line |
|------|-----------|-------------|
| 1 | SettingsDefinitionRegistry skeleton + initial entries | 1996 |
| 2 | Typed config models (Pydantic v2 BaseModel subclasses) | 1997 |
| 3 | LocalMachineConfig store (atomic write + JSON backend + schema versioning) | 1998 |
| 4 | SecretProvider (DPAPI primary backend + Fernet fallback + plaintext-prohibited) | 1999 |
| 5 | RoleProfile registry (declarative profiles + capability flags) | 2000 |
| 6 | IdentityContext (frozen Pydantic model + provider) | 2001 |
| 7 | DatabaseConfig injection contract (integration with `02_database/future`) | 2002 |
| 8 | SettingsStorageRepository integration (Configuration consumes Database adapter) | 2003 |
| 9 | Config migration framework (forward-only + backup-before-migrate + version transitions) | 2004 |
| 10 | UI boundary adapter (SettingsPolicy + ConfigWriteAPI) | 2005 |
| 11 | Communication token integration (SecretProvider consumed by Communication) | 2006 |
| 12 | Services config injection (per-service config types + injection at Service init) | 2007 |
| 13 | Cache invalidation (synchronous post-write hooks + generation counters) | 2008 |
| 14 | First-run flow integration (no late-wizard restart) | 2009 |
| 15 | Tests + static checks (coverage of §19 acceptance matrix) | 2010 |

### 5.1 Forbidden Orderings (per `§20.3`)

- ❌ SecretProvider قبل LocalMachineConfig store (entropy depends on local path) — line 2034.
- ❌ DatabaseConfig injection قبل SecretProvider (DB password needs SecretProvider) — line 2035.
- ❌ UI boundary قبل Registry — line 2036.
- ❌ Migration framework قبل Registry — line 2037.
- ❌ Cross-process invalidation قبل single-process invalidation — line 2038.
- ❌ First-run flow قبل all dependencies — line 2039.

---

## 6. Acceptance Criteria

per `06_configuration_and_identity/future/00_*.md` § Acceptance + `01_*.md §19` (Implementation Acceptance):

- [ ] Single SettingsDefinitionRegistry as source of truth (per `01_*.md §5`).
- [ ] Default values declared **مَرَّة واحدة** in Registry (per `§4` line 81).
- [ ] لا `DEFAULT_X = ...` constants خارج Registry (per `§4` line 82).
- [ ] Local/shared/secret split via Registry-declared `ownership: 'local' | 'shared' | 'secret'` (per `§4` line 139).
- [ ] SecretProvider 3-tier (DPAPI / Fernet / **Plaintext PROHIBITED for required secrets** per `§3.6`).
- [ ] F-004 entropy lock invariant CRITICAL (per Manifest §4.4 line 169 — DO NOT loosen).
- [ ] Per-install salt 32-byte (F-27).
- [ ] IdentityContext frozen Pydantic (per Manifest §4.12 + Architecture §6.4.1).
- [ ] RoleProfile declarative (per architecture §6.5).
- [ ] Cache invalidation via Eventing post-commit hooks (per `§20.1 step 13`).
- [ ] First-run flow بدون late-wizard restart (per architecture — MAIN-11 retired).

### 6.1 Test Coverage

- [ ] Pydantic v2 BaseModel + SecretStr usage tested.
- [ ] Atomic write tested for LocalMachineConfig.
- [ ] DPAPI/Fernet round-trip tested.
- [ ] Schema versioning + migration tested.
- [ ] Hypothesis tests for path validation + entropy generation.

---

## 7. Tripwires

| Tripwire | Mitigation in Phase 2 |
|----------|------------------------|
| **TW-08** (Manifest §7.1 open) | Phase 2 يَستَخدِم baseline F14 (pywin32) + F15 (cryptography) + B6 (Pydantic) + B7 (pydantic-settings). |
| **TW-09** (anti-patterns) | static checks: forbid `_global_` / `_app_config` module-level globals. forbid `# F-008 invariant` comment-only protection. |

---

## 8. Risks

| Risk | Mitigation in Phase 2 |
|------|------------------------|
| **R-04** (Token at-rest F-004 regression) | F-004 entropy lock CRITICAL invariant. preservation test: 2 concurrent callers → bytes متطابقة. |
| **R-12** (dependency upgrade) | baseline pins B6 + B7 + F14 + F15. |

---

## 9. Static Checks / CI

### 9.1 New Static Checks (WARNING mode)

- Forbid `from pydantic import BaseSettings` (use pydantic-settings — per B7).
- Forbid `@validator(` Pydantic v1 patterns (per B6).
- Forbid `class Config:` inside BaseModel (per B6).
- Forbid module-level `_app_config` / `_secret_store` globals (per Architecture Rules §7.1).
- Forbid raw token / password في log lines (per Manifest §5 PII redaction).
- Forbid plaintext fallback for required secrets (per `§3.6`).

### 9.2 Forbidden Imports

- ❌ `from sqlalchemy.orm import Session` (per A4).
- ❌ Direct `event_bus` import (use `EventPublisher` Protocol from Phase 1).
- ❌ Direct `circuit_breaker` import (use `BreakerRegistry` if needed).

---

## 10. Phase Completion Gate

- [ ] §6 Acceptance Criteria كلها ✅.
- [ ] Universal Quality Gates §1.1-1.9.
- [ ] phase report مَكتوب في `reports/execution/phase_02_configuration_identity_completion.md`.
- [ ] لم يُلمَس `Code/` legacy.
- [ ] Steps 7, 8, 10, 11, 12 = Protocol contracts complete (concretes deferred to relevant phases).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Phase 2 spec مَكتوبَة. تَنفيذ بَعد Phase 1 completion.
