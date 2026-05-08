# 11 — Consumers (Cross-Layer Dependencies)

## 1. الغرض

تَوصيف من يَستهلك Communication layer + كيف. يَكشف الـ surface المُعَرَّضة للـ refactor.

## 2. الـ Consumer Map

### 2.1 main.py — entry point
**الاستهلاك**:
- `event_bus.set_root(qmainwindow)` — bootstrap.
- `api_client.configure(...)` (client mode).
- `change_listener.start()` (client mode).
- `server_watchdog.start(api_client)` (client mode).
- `launcher.start_rpc_server(...)` (server mode).
- `scheduler.init(notification_queue) + start()` (server/standalone).
- `rpc_app.subscribe_change_log(...)` (server mode، indirect via launcher).

**حالات الـ mode**:
- standalone: scheduler + event_bus فقط.
- server: launcher + rpc_app + scheduler + event_bus + LAN discovery.
- client: api_client (monkey-patch sys.modules) + change_listener + watchdog + event_bus.

**Coupling level**: highest. main.py orchestrates entire startup sequence.

### 2.2 UI layer (~50+ files)

**event_bus consumers** (~30+ files):
- `ui/redesign/main_window.py`، `ui/redesign/cases_table.py`، `ui/redesign/record_form.py` — subscribe to: case_added/updated/deleted/restored، columns_changed، statuses_changed، SETTINGS_CHANGED، FORCE_RESYNC.
- `ui/redesign/import_wizard.py` — subscribe to: IMPORT_PROGRESS_UPDATE، IMPORT_IN_PROGRESS_START.
- `ui/redesign/settings_dialog.py` — subscribe to: SETTINGS_CHANGED، DB_HEALTH_DEGRADED.
- `ui/redesign/notification_panel.py` — subscribe to: NOTIFICATION_DROPPED، CIRCUIT_BREAKER_OPENED/CLOSED.
- `modules/tray.py` — subscribe to: SERVER_UNREACHABLE/RECONNECTED، CIRCUIT_BREAKER_OPENED، AUDIT_LOG_FAILURE.
- `ui/redesign/diagnostic_dialog.py` — calls `api_client.diagnostic()` (client mode).

**api_client consumers** (~22 files):
- All UI views that read/write data → cases_db proxy → api_client (in client mode).
- import_validator + import_writer + excel_importer + excel_exporter (proxied).
- `ui/redesign/diagnostic_dialog.py` — calls `api_client.diagnostic()`.

**Coupling pattern**:
- UI consumes via `event_bus` events (loose).
- UI consumes data layer via proxied modules (transparent).
- UI doesn't know it's RPC vs local.

### 2.3 Business Logic layer

**event_bus consumers** (logic.py):
- Publishes: `NOTIFICATION_DROPPED`، `AUDIT_LOG_FAILURE`، `SETTINGS_CHANGED` post-write (HI-2 hook).
- Subscribes: `SETTINGS_CHANGED` (defensive layer).

**scheduler consumer**:
- Schedules `logic.run_check_cycle` via `run_protected_cycle` (every CHECK_INTERVAL min).

**circuit_breaker consumer**:
- scheduler integrates breaker around check cycle.
- Batch 10: AuthenticationError bypass.

### 2.4 Database layer (Repository)

**event_bus publishers**:
- `cases_db.insert_case` → `case_added`.
- `cases_db.update_case` → `case_updated`.
- `cases_db.delete_case` (soft) → `case_deleted`.
- `cases_db.undelete_case` → `case_restored`.
- `cases_db.atomic_reset_notified` → `daily_reset_ok`.
- `column_meta_db.add_column` etc. → `columns_changed`.
- `status_db.add_status` etc. → `statuses_changed`.
- `import_writer.write` → `import_completed`.
- `history_db.cleanup_old_records` → `history_cleaned`.
- `cases_db.purge_old_deletions` → `deletions_purged`.

**rpc_app consumer**:
- subscribes to all 9+ events for change_log.
- writes to `change_log` table (v22 schema).

### 2.5 Server layer

**launcher.py consumers**:
- `rpc_app` (configure + subscribe + state).
- `database` (initialize_database_safely).
- `tls_cert` (ensure_self_signed_cert).
- `lan_discovery` (start_responder/stop_responder).
- `app_config` (load + read).
- `write_lock` (drain probe على shutdown).

**rpc_app.py consumers**:
- `cases_db`، `settings_db`، `column_meta_db`، `mapping_db`، `status_db`، `history_db` — full data layer.
- `import_writer`، `import_validator`، `excel_importer`، `excel_exporter` — import pipeline.
- `case_service` — high-level service.
- `logic` — business logic (R9-1).
- `database` — VALID_SCOPES، init flow.
- `event_bus` — subscribe + publish.
- `app_state` — ContextVars (current_user، current_ip، current_scope).
- `write_lock` — outer lock في write paths.
- `rpc_types` — encoding.

**cutover_verify.py consumers**:
- `sqlite3` directly (read-only audit).

### 2.6 Tests (~50+ test files)

**Critical pinned invariants**:
- `tests/test_rpc_F24_allowlist_before_idem.py` — F-24 ordering invariant.
- `tests/test_api_client_F18_F19_F20.py` — F-18 atomic snapshot، F-20 timeout.
- `tests/test_rpc_types.py`، `test_F007_permission_error_round_trip.py` — codec coverage.
- `tests/test_circuit_breaker.py`، `test_batch10_auth_error_breaker.py`.
- `tests/test_batch06_server_reliability.py`، `test_round6.py` — change_listener.
- `tests/test_F011_mark_notified_tombstone.py` — F-011 contract (BL).

### 2.7 Standalone tools

- `cutover_verify.py` — CLI audit.
- `scripts/*` — diagnostic tools (likely consume api_client OR direct DB).

## 3. الـ Consumer Categories

### 3.1 Strong consumers (Communication = essential infrastructure)
- `main.py` — orchestrates.
- UI — pub/sub + data access.
- BL — pub/sub.
- DB — pub/sub.
- Server endpoints (rpc_app self-consumes).

### 3.2 Acceptable cross-cutting
- event_bus (loose pub/sub).
- write_lock (lock chain).
- app_state (ContextVars).

### 3.3 Tight coupling (refactor risk)
- api_client + sys.modules monkey-patching.
- rpc_app function allowlist (12 modules + per-function lists).
- scheduler + logic.run_check_cycle.
- launcher + rpc_app initial state.

## 4. The Communication Layer's Outward Reach

```
                    ┌─── main.py (orchestration)
                    │
                    ├─── UI (~50 files, event_bus + api_client)
                    │
   Communication ───┼─── BL (~5 files, scheduler + event_bus)
   Layer            │
                    ├─── DB (~10 files, event_bus publishers)
                    │
                    ├─── Server (rpc_app self-consumes data layer)
                    │
                    └─── Tests (~50 files, behavior pinning)
```

## 5. Inward Dependencies (Communication consumes)

### 5.1 utils/ cross-cutting (acceptable)
- `app_config` — read settings.
- `app_state` — ContextVars.
- `helpers.BASE_DIR` — file paths.
- `setting_keys.Events` — event constants.
- `exceptions` — domain exceptions registered for transport.
- `path_safety` — sanitize_user_filename.
- `logger` — logging.
- `sentry_setup` — capture_exception.
- `write_lock` — outer lock.

### 5.2 modules/ data layer (rpc_app + scheduler + change_log)
- `database` — VALID_SCOPES، initialize، notification_dead_letter.
- `cases_db`، `settings_db` (etc.) — RPC dispatch targets.
- `tray` — show_balloon (UI integration).
- `file_manager` — delete_case_folder، cleanup_orphaned_folders.

### 5.3 External libraries
- `fastapi`، `uvicorn` (rpc_app + launcher).
- `requests` + `urllib3` (api_client).
- `apscheduler` (scheduler).
- `cryptography` (tls_cert + secret_store Tier 2).
- `win32crypt` (secret_store Tier 1، Windows-only).
- `PyQt6` (event_bus marshaller، server_watchdog QTimer).

## 6. التَفاعل بين Communication المُكَوِّنات داخلياً

### 6.1 launcher → rpc_app
- launcher.start_rpc_server → rpc_app.configure() + subscribe_change_log + run uvicorn.

### 6.2 rpc_app → event_bus
- rpc_app.subscribe_change_log → event_bus.subscribe (9+ events).
- rpc_app endpoint handlers → event_bus.publish (NOTIFICATION_DROPPED، AUDIT_LOG_FAILURE).

### 6.3 scheduler → rpc_app (R5-4 heartbeat)
- scheduler runs `record_change('heartbeat')` كل 5 min.

### 6.4 scheduler → upload_staging (cleanup_orphans)
- scheduler runs `upload_staging.cleanup_orphans` كل 24h.

### 6.5 api_client → upload_staging
- api_client._stage_file_specs → upload_staging.stage_for_upload.

### 6.6 change_listener → api_client + event_bus
- change_listener loop → api_client.poll_changes → event_bus.publish.

### 6.7 server_watchdog → api_client + event_bus
- watchdog tick → api_client.health → event_bus.publish (SERVER_*، RPC_*).

### 6.8 invite consumed by UI
- UI Settings dialog → invite.encode (operator share) / invite.decode (operator paste).

### 6.9 lan_discovery consumed by UI + launcher
- launcher.start_rpc_server → lan_discovery.start_responder.
- UI first-run wizard → lan_discovery.discover.

### 6.10 secret_store consumed by app_config + UI
- app_config reads/writes encrypted token via secret_store.encrypt/decrypt.
- UI Settings shows encryption tier.

### 6.11 tls_cert consumed by launcher + invite
- launcher → ensure_self_signed_cert.
- invite payload includes cert_fingerprint (= certificate_fingerprint(cert_path)).

### 6.12 server_setup consumed by UI first-run wizard
- UI → server_setup.configure_server_machine + detect_local_ipv4.

### 6.13 cutover_verify standalone
- لا integration. CLI tool فقط.

## 7. Cross-Layer Contract Summary

| Contract | Source | Consumer | Marker |
|----------|--------|----------|--------|
| Lock ordering write_lock → cycle_lock → ... | utils/write_lock + cases_db | rpc_app + scheduler | F-001، F-6 |
| Bearer + scope + user auth chain | rpc_app | api_client | F-003، R5-1، R7-1 |
| Idempotency cache (token, key) namespace | rpc_app | api_client | SRV-02 |
| F-14 cache clear على token rotation | rpc_app | (clients see cache invalidated) | F-14 |
| Cert fingerprint pin | tls_cert + invite | api_client | error.md #34 / C1 |
| Body size + JSON pathology cap | rpc_app | api_client | Batch 05 / Snake.md 3.2، Issue 013 |
| 5s write-lock budget | rpc_app | api_client | R6-15، SRV-16 |
| /changes long-poll protocol | rpc_app | change_listener | R3-1، R4-5، R5-4 |
| Epoch UUID per boot | rpc_app | change_listener | Batch 06 / Snake.md 3.10 |
| F-007 idempotent vs non-idempotent retry | api_client | UI (transparent) | F-007 |
| Atomic snapshot pattern | api_client | (long-lived threads) | F-18 |
| Session.headers immutable post-configure | api_client | (long-lived threads) | Batch 06 / Snake.md 3.25 |
| Lambda/local-function rejection في subscribe | event_bus | UI + BL + scheduler | F-004، EVT-02 |
| F-01 main-thread marshalling | event_bus | (all publishers) | F-01 |
| Heartbeat-protected staging | upload_staging | api_client._stage_file_specs | F-011 |
| Atomic quarantine pattern | upload_staging | (all stagers) | Phase 4 |
| Circuit breaker dual-clock | circuit_breaker | scheduler | Batch 07 / Snake.md 6.18 |
| AuthenticationError bypass | scheduler | breaker | Batch 10 |

## 8. Refactor Impact Analysis

### 8.1 Changing api_client signature
- Breaks ALL UI code (~22 direct callers + indirect via cases_db proxy).
- Breaks change_listener (poll_changes consumer).
- Breaks server_watchdog (health consumer).
- Tests pinned (F-18، F-19، F-20).

### 8.2 Changing event_bus API
- Breaks ALL subscribers (~50+ files).
- Tests pinned for lambda/local rejection.

### 8.3 Changing rpc_app endpoint signature
- Breaks api_client.
- Breaks change_listener.
- Tests pinned (F-24، multiple).

### 8.4 Changing scheduler.run_protected_cycle
- Breaks BL integration.
- Tests pinned (test_batch10_auth_error_breaker.py).

### 8.5 Changing launcher startup sequence
- Breaks main.py.
- Breaks integration tests.

### 8.6 Changing change_log protocol
- Breaks change_listener.
- Breaks UI cache invalidation.
- Tests pinned (test_batch06_server_reliability.py، test_round6.py).

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً (consumer pattern)

- main.py = single orchestration point للـ communication infrastructure.
- UI = consumer pattern via event_bus + transparent data layer.
- BL = consumer pattern via scheduler + event_bus (لا direct RPC).
- DB = publisher pattern (events fire post-commit).
- Server = self-host + self-consume data layer.
- Tests = pinning critical invariants.

### 9.2 ما لا يَنتقل بشكله الحالي

- main.py mode-switching logic (standalone/server/client) hardcoded.
- sys.modules monkey-patching pattern (api_client).
- Tight coupling: UI → cases_db (proxied) → api_client.
- Function allowlist hardcoded في rpc_app.
- Cross-file invariants (F-001، F-6، F-014، F-22) documented في comments فقط.

### 9.3 ما هو غير مَحسوم في current

- شَكل الـ orchestration (main.py vs container vs DI framework).
- شَكل الـ data layer access (proxy vs explicit client vs ORM-like abstraction).
- شَكل الـ event delivery (in-process pub/sub vs message broker vs reactive streams).
- شَكل الـ server-client trust (single-instance vs HA cluster vs cloud).
- هل cross-process events يَستخدمون نفس shape مثل in-process events?
- هل multi-tenancy على single server يُدعَم؟
- هل clients consume events (push) vs pull (long-poll only)؟
