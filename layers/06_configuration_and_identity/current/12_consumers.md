# 12 — Consumers (Cross-Layer Dependencies)

## 1. الغرض

تَوصيف من يَستهلك Configuration & Identity + كيف. يَكشف الـ surface المُعَرَّضة للـ refactor.

## 2. الـ Consumer Map

### 2.1 main.py — entry point + boot sequence
**استهلاك مَكثف**:
- `helpers.ensure_dirs()` (must be first).
- `app_config.exists()` → first-run wizard لو missing.
- `app_config.load()` → role detection.
- `app_config.role()` → mode-switching standalone/server/client.
- `app_state.load_active_scope_from_settings()`.
- `local_settings.get('theme')` → UI theme.
- `secret_store` (indirect via app_config token decrypt).
- `startup_manager.is_enabled()` → display state في settings_window.

**Coupling level**: highest. main orchestrates entire boot sequence.

### 2.2 Communication Layer (~10 files)
- **rpc_app.py**: reads token + bind_host + bind_port + tls_required + tls_fingerprint + allowed_caller_users + tokens (registry).
- **api_client.py**: reads token + server_host + server_port + tls_fingerprint + verify + default_query_limit.
- **launcher.py**: reads bind_host + bind_port + tls_auto_generate + tls_required.
- **change_listener.py**: reads role (client mode check via _is_client_mode()).
- **server_watchdog.py**: reads APP_VERSION (from app_config).
- **lan_discovery.py**: reads role + bind_port.
- **server_setup.py**: reads role + paths.
- **invite.py**: builds tradem://v1/ from token + tls_fingerprint + paths.
- **tls_cert.py**: writes tls_fingerprint + tls_cert_path + tls_key_path via update_atomic.
- **upload_staging.py**: reads staging_promote_timeout_seconds + staging_heartbeat_interval_seconds + staging paths.

### 2.3 Services & Jobs Layer
- **scheduler.py**: reads CHECK_INTERVAL + AUTO_BACKUP + MAX_BACKUPS + NOTIFY_STARTUP + REPEAT_NOTIFICATIONS + secondary_backup_path + backup_retention_count + watchdog_*.
- **import_writer.py**: reads IMPORT_BATCH_SIZE + IMPORT_MAX_ROWS + MAX_BACKUPS.
- **import_validator.py**: reads thresholds + status_types via DB.
- **excel_importer.py**: reads IMPORT_PEAK_MEMORY_MB_BUDGET (via constant + settings).
- **case_service.py**: reads scope (via app_state).
- **notifier.py**: reads notifications_enabled_on_this_pc (R3-6) + scope (per-row F-006).
- **file_manager.py**: reads CASE_FILES_DIR (helpers).
- **upload_staging.py**: reads staging paths + heartbeat config.

### 2.4 Database Layer
- **database.py**: uses DB_PATH (helpers) + db_wal_autocheckpoint_pages + db_wal_size_limit_bytes (M5).
- **cases_db.py**: uses ACTIVE_SCOPE via app_state for routing.
- **history_db.py**: uses HISTORY_RETENTION_DAYS for cleanup.
- **column_meta_db.py**: uses scope via app_state.
- **settings_db.py**: implements DB-backed settings (ME-3 sync with setting_keys).

### 2.5 Business Logic Layer
- **logic.py**: reads thresholds via settings_db (with M-01 generation guard).
- threshold cache shared with cases_db (M-01).

### 2.6 UI Layer
- **settings_window.py**: writes config + reads/writes local_settings + toggles startup_manager.
- **main_window.py**: reads theme (local_settings).
- **record_form.py**: reads scope (app_state).
- **import_wizard.py**: reads IMPORT_BATCH_SIZE + IMPORT_MAX_ROWS.
- **calendar_export_dialog.py**: reads scope.
- All windows pause/resume via app_state.

### 2.7 Tests (~20+ test files)
- `tests/test_app_config_*.py` — F-29، F-002، F-005، CFG-01، MAIN-14، Issue 009.
- `tests/test_secret_store_*.py` — F-004، F-27، F-027، SS-01.
- `tests/test_F004_concurrent_first_call_returns_identical_bytes_matching_disk.py` — F-004 critical invariant.
- `tests/test_local_settings_*.py` — F-008.
- `tests/test_app_state_*.py` — F-17، R7-1.
- `tests/test_files_root_*.py` — F-001، F-005.

## 3. الـ Consumer Categories

### 3.1 Strong consumers (Configuration & Identity = essential boot infrastructure)
- main.py — orchestrates entire boot.
- All Communication files — read auth + endpoint.
- All Services & Jobs files — read settings + scope.
- DB Layer — uses DB_PATH + ACTIVE_SCOPE.
- UI — pause/resume + scope + theme.

### 3.2 Acceptable cross-cutting
- helpers.BASE_DIR foundation (consumed everywhere).
- setting_keys constants (no imports = safe).
- app_state ContextVars (no imports = safe).

### 3.3 Tight coupling (refactor risk)
- secret_store ↔ app_config (encrypt/decrypt during load/save).
- app_config ↔ paths (files_root، staging_local، staging_unc).
- ME-3 sync (setting_keys.DEFAULTS ↔ settings_db.insert_defaults).
- ACTIVE_SCOPE flow (setting_keys + settings_db + app_state).

## 4. The Configuration & Identity Layer's Outward Reach

```
                   ┌─── main.py (boot orchestration)
                   │
                   ├─── Communication (~10 files: rpc_app, api_client, launcher, watchdog, invite, tls_cert)
                   │
   Configuration ──┼─── Services & Jobs (scheduler, import pipeline, exporters, notifier, file_manager)
   & Identity     │
                   ├─── Database (DB_PATH, ACTIVE_SCOPE, M5 WAL tuning)
                   │
                   ├─── BL (thresholds via settings_db with M-01 generation guard)
                   │
                   ├─── UI (settings_window, theme, scope, pause/resume)
                   │
                   └─── Tests (~20+ files, behavior pinning)
```

## 5. Inward Dependencies (Configuration & Identity consumes)

### 5.1 utils/ cross-cutting
- `helpers.BASE_DIR` — paths foundation.
- `setting_keys` constants — schema enum.
- `path_safety` — sanitization (touched-by, not owned).
- `messages` — error display (touched-by, not owned).

### 5.2 modules/
- `settings_db` — DB-backed settings (touched-by, owned by Database).

### 5.3 External libraries
- `pywin32` (win32crypt) — DPAPI Tier 1 (Windows-only).
- `cryptography` (Fernet + scrypt) — Tier 2.
- `winreg` — startup_manager (Windows-only).

## 6. Cross-Layer Contract Summary

| Contract | Source | Consumer | Marker |
|----------|--------|----------|--------|
| 3-role schema (standalone/server/client) | app_config | main + Communication + DB + Services | R4-13 |
| Token at-rest encrypted (3-tier) | secret_store + app_config | api_client + rpc_app + invite | F-004، F-27، F-027، SS-01 |
| ACTIVE_SCOPE persistence | app_state + setting_keys + settings_db | DB enrichment + UI | cross-layer |
| Per-request scope ContextVar | app_state | rpc_app middleware + DB enrichment | R7-1 |
| ME-3 schema sync | setting_keys + settings_db | logic + scheduler + UI | ME-3 |
| Generation guard (M-01) | setting_keys + settings_db + logic | BL threshold cache | M-01 |
| Post-write hook (HI-2) | settings_db + logic | BL threshold refresh | HI-2 |
| BASE_DIR foundation | helpers | all layers | 2026-04-18 unification |
| Path validation | path_safety | file_manager + upload_staging + import | PATH-01، M6 |
| Atomic config update | app_config | TLS cert auto-gen + token rotation | F-29 |
| tls_required default True | app_config | rpc_app + launcher | F-26 |
| MAIN-14 plaintext token >= 32 | app_config + secret_store | rpc_app + api_client | MAIN-14 |
| SRV-10 token preservation | app_config | TLS cert update flow | SRV-10 |
| F-004 entropy lock | secret_store | all encrypt/decrypt callers | F-004 |
| F-008 local_settings atomic | local_settings | UI settings + main | F-008 |
| F-11 NO mkdir at import | helpers | all consumers | F-11 |
| F-001 files_root fail-closed | files_root | file_manager | F-001 |
| F-005 reject empty paths | app_config + files_root | file_manager + staging | F-005 |
| MAIN-11 always-quote startup | startup_manager | settings_window | MAIN-11 |

## 7. Refactor Impact Analysis

### 7.1 Changing app_config schema
- Breaks ALL Communication files (token + endpoint shape).
- Breaks Services & Jobs (settings reading).
- Breaks DB layer (DB_PATH derivation).
- Tests pinned (test_app_config_*.py).

### 7.2 Changing secret_store API
- Breaks app_config (encrypt/decrypt).
- Breaks all token round-trips.
- Tests pinned (test_F004_*.py — concurrent invariant).

### 7.3 Changing app_state ContextVars
- Breaks rpc_app middleware (R7-1).
- Breaks DB enrichment (scope reading).
- Breaks UI (pause/resume).

### 7.4 Changing setting_keys
- Breaks logic.py (threshold reading).
- Breaks scheduler.py (interval keys).
- Breaks DB CHECK constraints (StrEnum value mismatch).
- Manual sync mit settings_db.insert_defaults() required.

### 7.5 Changing helpers paths
- Breaks DB layer (DB_PATH).
- Breaks file_manager (CASE_FILES_DIR).
- Breaks upload_staging (STAGING_DIR).
- Breaks import_writer (BACKUPS_DIR).

### 7.6 Changing local_settings keys
- Breaks settings_window (UI).
- Breaks notifier (R3-6 check).
- Breaks main (theme load).

### 7.7 Changing files_root.get() signature
- Breaks file_manager.

### 7.8 Changing startup_manager API
- Breaks settings_window (toggle UI).

## 8. ملاحظات للمستقبل

### 8.1 ما يَنتقل سلوكياً (consumer pattern)

- main.py = single boot orchestration point.
- Communication = consumer pattern via app_config + secret_store.
- Services & Jobs = consumer pattern via settings_db (with ME-3 sync).
- DB = consumer pattern via helpers.DB_PATH + setting_keys.
- BL = consumer pattern via settings_db (with M-01 generation guard).
- UI = consumer pattern via app_config + local_settings + app_state.

### 8.2 ما لا يَنتقل بشكله الحالي

- Manual ME-3 sync.
- secret_store ↔ app_config tight coupling.
- pywin32 + winreg Windows-only dependencies.
- Hardcoded subdirectory names.
- Module-level globals across most files.

### 8.3 ما هو غير مَحسوم في current

- شَكل الـ persistence (single JSON vs multi-file vs DB-config).
- شَكل الـ secret store (DPAPI/Fernet vs HSM vs cloud KMS).
- شَكل الـ identity (single token vs per-user vs OAuth).
- شَكل الـ scope propagation (ContextVar vs explicit).
- شَكل الـ schema sync (manual vs migration tool).
- شَكل الـ paths (helpers constants vs config-driven).
- هل services يَكونون standalone services أم modules؟
- هل multi-tenant config يُدعَم؟
- هل cross-platform DPAPI replacement يُضاف؟
