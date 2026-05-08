# 15 — Known Issues — Active (Configuration & Identity)

## 1. الغرض

مشاكل حالية مَعروفة في Configuration & Identity. لم تُحلّ بعد. توصيف فقط.

## 2. KNOWN LIMITATIONs / TRIPWIREs / TODOs

### 2.1 F-004 entropy lock = CRITICAL invariant (secret_store)
**KNOWN LIMITATION** (lines 247-282):
- DO NOT loosen `_entropy_lock`.
- DO NOT add fast-path that reads cache outside lock.
- DO NOT split lock across check + write.
**Tripwire**: violation = orphan entropy bytes → unrecoverable tokens.

### 2.2 SS-01 LOCAL_MACHINE scope trade-off (secret_store)
**Documented trade-off** (lines 58-75):
- Any local user can decrypt token if reads app_config.json.
- Mitigated by F-27 per-install entropy + LOCALAPPDATA ACL.
**Operator responsibility**: maintain ACL discipline على LOCALAPPDATA.

### 2.3 Tier 3 plaintext fallback (secret_store)
**KNOWN LIMITATION** (lines 553-559):
- لو neither DPAPI nor Fernet available → plaintext + WARNING.
- Acceptable في dev، degraded في production.
- WARNING logged + visible في Settings dialog.

### 2.4 Legacy DPAPI envelope compat (secret_store)
**KNOWN LIMITATION** (lines 589-620):
- Pre-F-27 envelopes (no entropy) supported.
- Two-attempt decrypt path.
- Deprecation pathway غير مَحسوم.
- Forward migration على next save (transparent upgrade).

### 2.5 Cross-platform DPAPI replacement
**KNOWN GAP**:
- DPAPI = Windows-only.
- macOS / Linux deployments fall back to Fernet (Tier 2).
- لا formal cross-platform secret store strategy.

### 2.6 ME-3 manual sync (setting_keys ↔ settings_db)
**KNOWN LIMITATION** (line 28 comment في setting_keys):
- DEFAULTS في setting_keys MUST sync مع settings_db.insert_defaults() manually.
- Drift risk على schema change.
- لا automated check.
**TRIPWIRE**: لو drift detected في tests → revisit sync mechanism.

### 2.7 Windows-only winreg (startup_manager)
**KNOWN GAP**:
- HKCU\Run = Windows.
- macOS launchd / Linux systemd unsupported.
- Frozen-only execution.

### 2.8 path_safety symlinked root TOCTOU
**KNOWN LIMITATION** (lines 46-64):
- `os.path.realpath()` follows symlinks → reaches symlink target.
- Documented non-defense.
- Operator MUST ACL parent of `cases_root` / `files_root` / `staging_root`.

### 2.9 path_safety max_len=200 hardcoded
**KNOWN**:
- May reject legitimate long filenames.
- eCryptfs / exFAT overflow protection.

### 2.10 messages hardcoded Arabic
**KNOWN LIMITATION**:
- لا i18n framework.
- Language switching = code change.
- لا English fallback (developer logs only).

### 2.11 messages stringly-typed keys
**KNOWN**:
- لا IDE autocomplete.
- typos silently return key as-is.

### 2.12 settings_window mutates Configuration directly
**KNOWN**:
- UI directly calls app_config.update_atomic + local_settings.set + startup_manager.enable.
- acceptable UI pattern لكن coupling عالي.

### 2.13 BASE_DIR computed at import (helpers)
**KNOWN**:
- Lifecycle assumption: LOCALAPPDATA env var available at import time.
- لو env var unset في unusual contexts → fallback to home/AppData.

### 2.14 Hardcoded subdirectory names (helpers)
**KNOWN**:
- 'data'، 'backups'، 'case_files'، '_staging' hardcoded.
- لا config-driven layout.

### 2.15 _DEFAULT_MAX_BACKUPS = 5 (helpers)
**KNOWN**:
- Hardcoded.
- Used as fallback لو caller passes invalid max_n.

### 2.16 cleanup_backups graceful على unlink failure
**KNOWN**:
- Failure logged + continue.
- Non-fatal.
- Old backups may accumulate لو persistent failure.

### 2.17 cleanup_backups max_n NOT from settings_db
**KNOWN** (line 162-166 comment):
- Caller passes max_n لـ avoid circular import.
- ME-3 sync responsibility on caller side.

### 2.18 app_config schema versioning غير explicit
**KNOWN**:
- `version` key لـ APP_VERSION (RPC negotiation).
- لا schema_version field.
- Migration tool غير مَوجود.

### 2.19 app_config staging_promote_timeout clamped [1, 300] (UPLD-01)
**KNOWN**:
- Hardcoded clamp range.
- May need adjustment لـ slow SMB / VPN.

### 2.20 Change-log retention 30 days hardcoded
**KNOWN** (settings_db level):
- Set to 0 لـ unbounded.
- documented في setting_keys + scheduler.

### 2.21 WAL size limit 64 MB hardcoded (M5)
**KNOWN**:
- Hard cap.
- Writes fail loudly لو exceeded.

### 2.22 ACTIVE_SCOPE ownership غير مَحسوم
**KNOWN**:
- Identity defines ContextVar (app_state).
- Database stores (settings_db).
- Cross-layer contract.
- Single owner غير مُحَدَّد.

### 2.23 secret_store ownership shared
**KNOWN**:
- Identity (token at-rest).
- Communication (security primitive).
- Single owner غير مَحسوم.

### 2.24 path_safety + messages = cross-cutting
**KNOWN**:
- Not Identity-owned.
- Documented في 09 + 10.
- مَكان الـ ownership مُسْتَقِل (cross-cutting layers).

### 2.25 startup_manager ownership shared
**KNOWN**:
- Identity (auto-startup decision).
- Lifecycle (system-level operation).
- Single owner غير مَحسوم.

### 2.26 Manual MAIN-11 always-quote
**KNOWN**:
- documented في comment + code.
- لو future caller forgets → silent boot failure.

### 2.27 R6-6 freeze/unfreeze removed (F-012)
**KNOWN**:
- Pre-fix attempt, removed entirely.
- ContextVar isolation sufficient.
- Issues 001 / 002 / 008 cleanup.
- Tests check absence (no zombie code).

### 2.28 Settings drift detection غير مَوجود
**KNOWN**:
- لا automated check بين setting_keys و settings_db.
- Tests cover known cases.
- لو schema changes → manual review required.

### 2.29 Frozen build pytest weaponization (cross-layer Communication)
documented في `04_communication/current/13_known_issues_active.md`. Mitigated by F-036 + Batch 05 / Snake.md 3.3.

### 2.30 Initial proxy install timing assumption (cross-layer Services)
documented في `05_services_and_jobs/current/16_known_issues_active.md`.

## 3. مشاكل بنيوية

### 3.1 11 ملفات في الطبقة
- 6 core (app_config، app_state، secret_store، local_settings، setting_keys، helpers).
- 2 routing (files_root، startup_manager).
- 3 touched-by (path_safety، messages، settings_db).
- Total ~3,479 سطر.

### 3.2 Multiple shared ownerships
- secret_store (Identity + Communication).
- settings_db (Identity + Database).
- path_safety (cross-cutting).
- messages (UI / Error Reporting).
- startup_manager (Identity + Lifecycle).

### 3.3 Module-level globals across files
- app_config: 2 (`_config`، `_config_lock`).
- app_state: 6 (`_lock`، `_pause_count`، `_active_scope`، `_current_scope_cv`، `_import_active`، `_import_canceller`).
- secret_store: 3 (`_entropy_cache`، `_entropy_cache_hash`، `_entropy_lock`).
- local_settings: 1 (`_lock`).
- helpers: 7 paths.

~19 globals total. acceptable.

### 3.4 Hidden cross-layer contracts
- ME-3 sync (setting_keys ↔ settings_db).
- M-01 generation guard.
- HI-2 post-write hook.
- ACTIVE_SCOPE flow.
- F-004 entropy lock invariant.
- F-29 atomic update.
- F-26 tls_required default.
- MAIN-14 plaintext token.
- SRV-10 token preservation.

### 3.5 Hardcoded thresholds + paths
- Various defaults documented في 13_boundary_violations.md §4.5.

### 3.6 Windows-specific primitives
- DPAPI (secret_store).
- winreg (startup_manager).
- LOCALAPPDATA env (helpers).

## 4. Tripwires موَثَّقة (من الكود)

- "DO NOT loosen entropy lock" (F-004 secret_store).
- "DO NOT add fast-path outside lock" (F-004).
- "DO NOT mkdir at module import" (F-11 helpers).
- "DO NOT silence unknown __type__" (Communication، not Identity).
- "DO NOT acquire write_lock في backup" (R3-5 scheduler، not Identity).
- "ALWAYS quote startup path" (MAIN-11).
- "ME-3 sync manual responsibility" (setting_keys comment).
- "F-002 fail-loud per-path" (helpers).
- "F-001 no silent fallback" (files_root).
- "Operator MUST ACL parent" (path_safety symlinked root).

## 5. Gaps في التوثيق

- Tests integrity للـ full Configuration boot flow (multi-file orchestration).
- Settings drift detection mechanism.
- Cross-platform secret store strategy.
- Cross-platform auto-startup.
- Schema migration tool.
- ACTIVE_SCOPE ownership decision.
- secret_store ownership decision.
- Multi-tenant config support.

## 6. الخلاصة

30 KNOWN LIMITATION + tripwire + active issue + 6 مشاكل بنيوية + 10 tripwires.
معظم الـ active issues = ownership questions، platform limitations، أو acceptable trade-offs.
الـ structural issues = shared ownerships + cross-layer contracts — تُعالَج في `future/`.
