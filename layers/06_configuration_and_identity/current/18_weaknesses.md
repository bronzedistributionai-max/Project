# 18 — Weaknesses (Configuration & Identity)

## 1. الغرض

ما يَجعَل الـ Configuration & Identity layer الحالية صعبة أو هشّة. توصيف فقط، لا future design.

## 2. Coupling Issues

### 2.1 secret_store ↔ app_config tight coupling
- app_config encrypt/decrypt token عبر secret_store على load/save.
- لو secret_store API يَتَغَيَّر → app_config breaks.
- acceptable لأن single concern (token at-rest).
- لكن boundary غير واضح.

### 2.2 secret_store shared ownership (Identity vs Communication)
- Identity perspective: token at-rest = identity material.
- Communication perspective: security primitive للـ pairing/auth.
- لا single owner.

### 2.3 settings_db shared ownership (Identity vs Database)
- Identity defines schema (StrEnum + DEFAULTS).
- Database stores.
- ME-3 sync = manual cross-layer responsibility.

### 2.4 path_safety = cross-cutting (not Identity-owned)
- documented في 09 + 13.
- مَكان الـ ownership غير مَحسوم.

### 2.5 messages = UI / Error Reporting (not Identity-owned)
- documented في 10.

### 2.6 startup_manager shared with Lifecycle
- documented في 08.

### 2.7 app_state ContextVar consumed by middleware
- Identity defines.
- Communication writes (per-request).
- Database reads (cases_db._resolve_scope).
- Cross-layer contract.

### 2.8 ACTIVE_SCOPE ownership غير مَحسوم
- Identity defines + loads on boot.
- Database stores.
- single owner مَطلوب.

### 2.9 settings_window directly mutates Identity state
- UI calls update_atomic + local_settings.set + startup_manager.enable.
- acceptable UI pattern لكن coupling عالي.

## 3. Code Structure Issues

### 3.1 11 ملفات في الطبقة
- 6 core (645 + 364 + 662 + 134 + 206 + 187 = 2198).
- 2 routing (96 + 212 = 308).
- 3 touched-by (194 + 95 + 684 = 973).
- Total ~3,479 سطر.

### 3.2 Module-level globals across files
- app_config: 2.
- app_state: 6.
- secret_store: 3.
- local_settings: 1.
- helpers: 7 paths.

~19 globals total. acceptable لكن testing complexity.

### 3.3 Hidden cross-layer contracts
- ME-3 sync (setting_keys ↔ settings_db).
- M-01 generation guard.
- HI-2 post-write hook.
- ACTIVE_SCOPE flow.
- F-004 entropy lock invariant.
- F-29 atomic update.
- F-26 tls_required default.
- MAIN-14 plaintext token.
- SRV-10 token preservation.

documented في code comments. typo doesn't fail at runtime.

### 3.4 Multiple secret tiers
- DPAPI / Fernet / plaintext.
- Tier 3 plaintext = WARNING-only.
- Legacy envelope compat increases complexity.

### 3.5 Hardcoded thresholds + paths
- 32-byte entropy file size.
- 200-char filename max_len.
- 30 ALERT_THRESHOLD_DAYS، 7 DANGER_THRESHOLD_DAYS.
- 500 SQLITE_BATCH_CHUNK، 5000 DEAD_LETTER_MAX.
- 5 _DEFAULT_MAX_BACKUPS.
- 10 staging_promote_timeout default.
- 64 MB WAL size limit.
- 200 default page autocheckpoint.
- 30s settings_restore_worker_wait_timeout.
- 'data'، 'backups'، 'case_files'، '_staging' subdirs.

Most configurable. some hardcoded.

### 3.6 Windows-only primitives
- DPAPI (secret_store Tier 1).
- winreg (startup_manager).
- LOCALAPPDATA env var (helpers).
- لا cross-platform fallback strategy formal.

### 3.7 Marker density
- ~50+ markers across files.

### 3.8 Coupling مع pywin32 + cryptography libraries
- لو library API يَتَغَيَّر → secret_store breaks.

### 3.9 sys.modules monkey-patching (cross-layer Communication)
- mentioned for completeness — Identity not owned.

### 3.10 F-37b cached formula values (cross-reference only — NOT Identity-owned)
- ليست weakness مَملوكة لهذه الطبقة.
- تَخص `excel_importer` في Services & Jobs.
- مَوَثَّقة في `05_services_and_jobs/current/`.
- لا تُسْتَخدَم كمدخل عند كتابة `configuration_and_identity/future`.

## 4. Configuration Rigidity

### 4.1 Single-file JSON storage (app_config)
- Adding optional fields = code change في DEFAULTS.

### 4.2 Hardcoded `_REQUIRED_BY_ROLE` + `_PATH_FIELDS_BY_ROLE`
- Adding role = code change.

### 4.3 ME-3 manual sync
- Adding new setting = update setting_keys + settings_db + DB schema migration.
- لا automated check.

### 4.4 Hardcoded subdirectory names (helpers)
- 'data'، 'backups'، 'case_files'، '_staging'.
- لا config-driven layout.

### 4.5 Hardcoded Arabic in messages
- Language switching = code change.

### 4.6 Hardcoded scrypt parameters (Fernet Tier 2)
- N=2^14، r=8، p=1، dklen=32.

### 4.7 Hardcoded reserved name list (path_safety)
- CON، PRN، AUX، NUL، COM1-9، LPT1-9.

### 4.8 Hardcoded subfolder pattern regex
- `[\w\-. ]{1,64}`.

### 4.9 Hardcoded entropy file size (32 bytes)

### 4.10 Hardcoded MAIN-11 always-quote responsibility
- documented في comment + code.
- لو future caller bypasses → silent boot failure.

### 4.11 IPv6 / cross-platform NOT supported
- mentioned cross-layer.

## 5. Robustness Concerns

### 5.1 F-004 entropy lock = CRITICAL invariant
- KNOWN LIMITATION explicit.
- DO NOT optimize.
- Tripwire-protected coupling — invariant غير قابل للاكتشاف بـ static analysis.
- worst-case = orphan entropy → unrecoverable tokens.

### 5.2 SS-01 LOCAL_MACHINE trade-off
- Same-machine local user reads token if reads app_config.json.
- Mitigated by F-27 entropy + LOCALAPPDATA ACL.
- Operator ACL discipline required.

### 5.3 Tier 3 plaintext fallback
- Security WARNING-only.
- Acceptable في dev، degraded في production.

### 5.4 Legacy DPAPI envelope compat
- Pre-F-27 saved tokens supported.
- Two-attempt decrypt path.
- Deprecation pathway TBD.

### 5.5 Cross-platform DPAPI replacement
- Not formal.
- macOS / Linux fall back to Fernet (Tier 2).

### 5.6 ME-3 manual sync
- Drift risk على schema change.
- لا automated check.

### 5.7 Windows-only winreg
- Cross-platform startup unsupported.
- Frozen-only execution.

### 5.8 path_safety symlinked root TOCTOU
- Documented non-defense.
- Operator ACL responsibility.

### 5.9 path_safety max_len=200 hardcoded
- May reject legitimate long filenames.

### 5.10 BASE_DIR computed at import
- Lifecycle assumption (LOCALAPPDATA available).

### 5.11 _DEFAULT_MAX_BACKUPS = 5 hardcoded
- Used as fallback لو caller passes invalid max_n.

### 5.12 cleanup_backups graceful على unlink failure
- Failure logged + continue.
- Old backups may accumulate لو persistent failure.

### 5.13 No automated full Configuration boot flow tests
- Pinned tests cover key fixes (F-004، F-29، F-005، F-008، F-17، R7-1، CFG-01).
- Multi-file orchestration coverage gap.

### 5.14 No metrics on Configuration health
- لا p95/p99 latency.
- لا error rate buckets.
- لا audit trail of config changes.

### 5.15 ME-3 sync = comment-only
- documented في setting_keys line 28.
- لا compile-time guard.

### 5.16 secret_store ownership غير مَحسوم
- Cross-layer (Identity + Communication).

### 5.17 ACTIVE_SCOPE ownership غير مَحسوم
- Cross-layer (Identity + Database).

### 5.18 settings_window UI mutation
- بـoundary violation potential.
- acceptable UI pattern لكن needs documentation.

### 5.19 No schema versioning في app_config
- `version` key لـ APP_VERSION (RPC negotiation).
- لا schema_version field.
- Migration tool غير مَوجود.

### 5.20 F-37b cached formula values (cross-reference only)
- duplicate of §3.10 above.
- ليست Identity-owned. مَوَثَّقة في Services & Jobs reports.
- لا تُسْتَخدَم كمدخل لـ `configuration_and_identity/future`.

## 6. Concurrency Issues

### 6.1 F-004 entropy lock = subtle invariant
- DO NOT optimize fast-path.
- Tripwire-protected.

### 6.2 Multiple lock instances
- app_config: 1 (`_config_lock` RLock).
- app_state: 1 (RLock + ContextVars).
- secret_store: 1 (`_entropy_lock`).
- local_settings: 1 (Lock).
- file_manager + upload_staging + ... (cross-layer).

### 6.3 Cross-layer lock ordering
- write_lock → cycle_lock → ... documented في DB + BL.
- Configuration & Identity = downstream consumer.

### 6.4 ContextVar semantics
- per-task (asyncio) vs per-thread (sync) subtle.
- R7-1 relies على correct middleware behavior.

### 6.5 RLock re-entrancy invisible (app_state)
- callbacks may recursive acquire.
- لا runtime detection.

### 6.6 Concurrent config update
- F-29 single-lock acquisition.
- subtle: forget to use update_atomic → race.

### 6.7 Concurrent local_settings set
- F-008 lock serializes.
- get() doesn't hold lock — read may race with concurrent write (acceptable for read-heavy).

### 6.8 Heartbeat thread + main thread (cross-layer upload_staging)
- mentioned cross-layer.

## 7. Validation/Quality

### 7.1 No type-safety on config values
- raw dict access.
- لا dataclass / pydantic validation.

### 7.2 Hidden contracts in code comments
- documented في 3.3 above.

### 7.3 Hardcoded thresholds without justification documents
- 30 ALERT_THRESHOLD_DAYS، 7 DANGER_THRESHOLD_DAYS، 32 MIN_TOKEN_LENGTH = arbitrary.
- لا centralized justification doc.

### 7.4 No metrics on Identity health
documented في 5.14 above.

### 7.5 Scattered observability
- Multiple log levels.
- لا structured logging.

### 7.6 messages stringly-typed keys
- لا IDE autocomplete.
- typos silently return key as-is.

## 8. Structural Limitations

### 8.1 Single-file JSON storage
documented في 4.1 above.

### 8.2 Manual ME-3 sync
documented في 4.3 above.

### 8.3 Windows-only primitives
documented في 3.6 above.

### 8.4 No cross-platform secret store strategy
documented في 5.5 above.

### 8.5 No cross-platform startup
documented في 5.7 above.

### 8.6 Hardcoded subdirectory layout
documented في 4.4 above.

### 8.7 No multi-tenant config support

### 8.8 sys.modules monkey-patching (Communication owns)
documented cross-layer.

### 8.9 Initial proxy install timing assumption (Services)
documented cross-layer.

## 9. Documentation Gaps

### 9.1 GOOD.md / external docs referenced
- Some markers reference external docs.

### 9.2 R5-4 heartbeat = scheduler-only assumption (cross-layer)

### 9.3 F-001 / F-022 / F-031 cross-layer (mostly Communication / Services)

### 9.4 F-31 lock snapshot pattern (Services-owned)

### 9.5 No automated tests for full Configuration boot flow
documented في 5.13 above.

### 9.6 KNOWN LIMITATION: F-004 heartbeat-as-mitigation tripwire
documented في 5.1 above.

## 10. ملخّص

~50 weakness في 9 فئات. الأكثر إيلاماً:

1. **secret_store shared ownership** (Identity + Communication).
2. **settings_db shared ownership** (Identity + Database).
3. **ME-3 manual sync** (setting_keys ↔ settings_db) = brittle.
4. **path_safety + messages = cross-cutting** (not Identity-owned).
5. **Windows-only primitives** (DPAPI، winreg، LOCALAPPDATA).
6. **F-004 entropy lock = CRITICAL invariant** (tripwire-protected).
7. **Hidden cross-layer contracts** (F-12، R3-5، R5-4، ME-3، M-01، HI-2).
8. **Hardcoded thresholds (10+)**.
9. **No automated full boot flow tests**.
10. **Tier 3 plaintext fallback** (security WARNING-only).
11. **ACTIVE_SCOPE ownership غير مَحسوم**.
12. **app_config single-file JSON storage**.
13. **No schema versioning** (only APP_VERSION).
14. **Hardcoded Arabic** في messages.
15. **No type-safety على config values**.

الـ trade-off: Configuration & Identity handled growing complexity via patches، الطبقة **الأنظف معمارياً** في المشروع لكن **technical debt مَوجود**.

الـ behaviors load-bearing (تقرير 17) تَستحق الحفاظ — الـ implementations تُحَسَّم في `future/`.
