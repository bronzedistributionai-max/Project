# 03 — Configuration & Identity Evidence

## المصدر

`layers/06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md` — **§20 Build Sequencing** (lines 1993-2041).

## §20.1 Order — 15 Steps (verbatim)

| Step | Component | Source line |
|------|-----------|-------------|
| 1 | SettingsDefinitionRegistry skeleton + initial entries (subset for MVP) | 1996 |
| 2 | Typed config models (Pydantic v2 BaseModel subclasses for DatabaseConfig، CommunicationConfig، LocalMachineConfig) | 1997 |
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

## §20.3 What must NOT happen out of order (verbatim)

- ❌ SecretProvider before LocalMachineConfig store (entropy depends on local path) — line 2034.
- ❌ DatabaseConfig injection before SecretProvider (DB password needs SecretProvider) — line 2035.
- ❌ UI boundary before Registry (UI consumes Registry metadata) — line 2036.
- ❌ Migration framework before Registry (migrations operate on Registry-defined keys) — line 2037.
- ❌ Cross-process invalidation before single-process invalidation (the latter is foundation) — line 2038.
- ❌ First-run flow before all dependencies (wizard composes everything) — line 2039.

## Critical Cross-Phase Dependencies

| Step | يَتَطَلَّب من Phase آخَر |
|------|----------------------------|
| 7 (DatabaseConfig injection) | DTO created in Phase 2; consumed in Phase 4 |
| 8 (SettingsStorageRepository) | Protocol defined in Phase 2; implementation في Phase 4 (Database) |
| 11 (Communication token) | Protocol في Phase 2; consumer في Phase 7 |
| 12 (Services config injection) | Protocol في Phase 2; consumer في Phase 6 |
| 13 (Cache invalidation) | Eventing in Phase 1; usage in Phase 2 |

## استخلاص للـ Roadmap

- **Phase 2 = Configuration** يَحوي **steps 1-15** كاملاً.
- Foundation steps 1-6 = Configuration core (تَنتَهي قَبل Phase 4).
- Steps 7, 8, 10, 11, 12 = **Protocol contracts في Phase 2**؛ implementations في Phases 4, 6, 7, 8.
- Step 13 (Cache invalidation) يَستَخدِم Cross-Cutting Eventing من Phase 1.
- Step 14 (First-run flow) في Phase 2 لكن قد يَتَكامَل مع Phase 9 (Lifecycle) at boot.
- Step 15 (Tests + static checks) ضِمن Phase 2.

## القَرارات المَدعومَة بهذا الـ Evidence

1. **Phase 2 = Configuration foundation + Protocol contracts**.
2. **SecretProvider قبل DatabaseConfig** (per §20.3 line 2035).
3. **SettingsStorageRepository = Database-owned، Configuration-consumed** (per Manifest §4.5).
4. **Pydantic v2 typed config (per `01_*.md §4` line 164)**.
5. **Plaintext PROHIBITED for required secrets** (per `01_*.md §3.6` + `decisions/baseline/F15_cryptography.md`).

## تاريخ القراءَة

2026-05-07 — Read lines 1993-2052 (verbatim).
