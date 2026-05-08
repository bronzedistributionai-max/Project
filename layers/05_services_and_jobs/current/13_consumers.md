# 13 — Consumers (Cross-Layer Dependencies)

## 1. الغرض

تَوصيف من يَستهلك Services & Jobs + كيف. يَكشف الـ surface المُعَرَّضة للـ refactor.

## 2. الـ Consumer Map

### 2.1 main.py
- `scheduler.init(notification_queue) + start()` (server/standalone modes).
- `notifier.set_root(qmainwindow) + set_view_details(callback)` (UI modes).

### 2.2 UI Layer (~30+ files)

**Import wizard**:
- `ui/redesign/import_wizard.py` → excel_importer.read_file، import_validator.validate، import_writer.write.
- progress_callback + cancel_event.

**Record forms**:
- `ui/redesign/record_form.py` → case_service.create_case + update_case.
- file_specs + general_files.
- SaveResult.file_warnings displayed.

**Export dialogs**:
- `ui/redesign/export_dialog.py` → excel_exporter.export_cases.
- `ui/redesign/calendar_export_dialog.py` → ical_exporter.export_cases.

**File management**:
- `ui/common_actions.py` → file_manager.copy_files، delete_case_folder، open_case_folder.

**Notifications**:
- `modules/tray.py` → subscribes CIRCUIT_BREAKER_OPENED/CLOSED، DB_HEALTH_DEGRADED، AUDIT_LOG_FAILURE.

### 2.3 Server Layer

**rpc_app.py**:
- whitelists `case_service`، `import_writer`، `import_validator`، `excel_importer`، `excel_exporter`.
- intercepts `import_writer.write` for session manufacture (R2-3).
- F-025 staging boundary on `excel_importer.read_file`.

**launcher.py**:
- bootstraps scheduler indirectly (via main.py).
- subscribes change_log handlers — relies on scheduler heartbeat (R5-4).

### 2.4 Communication Layer

**api_client.py** (client mode):
- imports `upload_staging.stage_for_upload` for F-4 file staging.
- proxies case_service، import_*، excel_*.

**change_listener.py**:
- consumer of scheduler heartbeat events.

### 2.5 Business Logic Layer

**logic.py**:
- `run_check_cycle(notification_queue)` called by scheduler.
- publishes events consumed by scheduler subscribers.
- threshold cache shared with cases_db.

### 2.6 Database Layer (Repository)

**cases_db**:
- consumed by case_service، import_writer، excel_exporter.
- publishes events caught by scheduler subscribers.

**history_db**:
- consumed by case_service، notifier، scheduler.

**column_meta_db**:
- consumed by case_service، import_validator، import_writer، excel_exporter، ical_exporter، notifier.

### 2.7 Tests (~40+ test files)

**Critical pinned invariants**:
- `tests/test_F011_mark_notified_tombstone.py` — F-011 contract.
- `tests/test_F018_*` — atomic snapshot pattern.
- `tests/test_circuit_breaker.py`، `test_batch10_auth_error_breaker.py`.
- `tests/test_F38_backup_fallback.py`.
- `tests/test_CR_01_atomic_import.py`.
- `tests/test_F31_lock_snapshot.py`.

## 3. الـ Consumer Categories

### 3.1 Strong consumers (Services & Jobs = essential infrastructure)
- main.py — orchestrates scheduler + notifier startup.
- UI — import + export + case CRUD + notifications.
- rpc_app — whitelists services for RPC dispatch.
- BL — scheduler runs check_cycle.

### 3.2 Acceptable cross-cutting
- event_bus (loose pub/sub).
- write_lock (lock chain).
- app_state (ContextVars).

### 3.3 Tight coupling (refactor risk)
- scheduler → tray UI direct call.
- scheduler → rpc_app heartbeat (R5-4).
- case_service → file_manager + cases_db + history_db + column_meta_db + event_bus.
- import_writer → cases_db + database (Engine direct) + column_meta_db + settings_db.

## 4. The Services & Jobs Outward Reach

```
                    ┌─── main.py (lifecycle)
                    │
                    ├─── UI (~30 files: import, export, forms, file ops, tray)
                    │
   Services & Jobs ─┼─── BL (scheduler runs run_check_cycle)
   Layer            │
                    ├─── DB (services consume cases_db، history_db، column_meta_db)
                    │
                    ├─── Server (rpc_app whitelists + intercepts)
                    │
                    ├─── Communication (api_client → upload_staging، change_listener → scheduler events)
                    │
                    └─── Tests (~40 files, behavior pinning)
```

## 5. Inward Dependencies (Services & Jobs consumes)

### 5.1 utils/ cross-cutting (acceptable)
- `app_config` — settings.
- `app_state` — ContextVars.
- `helpers.BACKUPS_DIR` — paths.
- `setting_keys.Events` — event constants.
- `exceptions` — domain exceptions.
- `path_safety` — sanitize_user_filename.
- `files_root` — UNC routing.
- `date_utils` — to_date، utc_filename_stamp.
- `event_bus` — pub/sub.
- `logger` — logging.
- `sentry_setup` — capture_exception.
- `write_lock` — outer lock.

### 5.2 modules/ (Repository)
- `database` — get_connection، VALID_SCOPES، optimize_database.
- `cases_db`، `history_db`، `column_meta_db`، `mapping_db`، `status_db`، `settings_db`.

### 5.3 modules/ (cross-layer)
- `logic` — run_check_cycle (BL).
- `tray` — show_balloon (UI).
- `api_client` — proxied (in client mode).
- `file_manager`، `upload_staging`.

### 5.4 server/ (Communication)
- `rpc_app.record_change('heartbeat')` (R5-4).

### 5.5 External libraries
- `apscheduler` (scheduler).
- `pandas` + `openpyxl` (excel_importer + excel_exporter).
- `PyQt6` (notifier QDialog).

## 6. التَفاعل بين Services الداخلية

### 6.1 scheduler → notifier (indirect via queue)
- scheduler runs check_cycle → logic populates `notification_queue`.
- main thread reads queue → notifier.show().

### 6.2 scheduler → upload_staging (cleanup_orphans)
- daily 24h sweep.

### 6.3 scheduler → file_manager (cleanup_orphaned_folders)
- post-purge_deletions reconciliation (F-014).

### 6.4 case_service → file_manager + upload_staging
- multi-step Save with file copy.

### 6.5 import_writer → excel_importer (indirect via UI flow)
- excel_importer.read_file → import_validator.validate → import_writer.write.

### 6.6 excel_exporter → cases_db + column_meta_db
- read all cases + column meta.

### 6.7 ical_exporter → column_meta_db
- per-scope column resolution (cached per call).

### 6.8 scheduler → circuit_breaker
- run_protected_cycle uses breaker.

### 6.9 scheduler → file_manager (purge_deletions)
- write_lock-coordinated DB + folder delete.

## 7. Cross-Layer Contract Summary

| Contract | Source | Consumer | Marker |
|----------|--------|----------|--------|
| run_check_cycle returns notification candidates | logic (BL) | scheduler | core orchestration |
| Lock ordering write_lock → cycle_lock | cross-cutting | scheduler + import_writer | F-001 |
| F-011 mark_notified_batch raises | cases_db (Repo) | logic + scheduler | F-011 |
| Reset chain (atomic_reset_notified → reset_dead_letter) | cases_db | scheduler (publishes MIDNIGHT_RESET) + main thread | Batch 03 / Snake.md 6.3 |
| Threshold cache shared | cross-layer (Repo ↔ Domain) | logic + cases_db | M-01 |
| F-12 main-thread atomic_reset_notified | cross-cutting | scheduler publishes، main thread executes | F-12 |
| R3-5 backup write_lock prohibition | scheduler | self (tripwire) | R3-5 |
| R5-4 heartbeat scheduler → rpc_app | scheduler + rpc_app | cross-layer | R5-4 |
| F-014 reconciliation | scheduler + file_manager + cases_db | cross-layer | F-014 |
| Patch 1 #20 atomic purge | scheduler + cases_db + file_manager | cross-layer | Patch 1 #20 |
| F-017 generation guard | import_validator + import_writer + column_meta_db | cross-cutting | F-017 |
| F-018 tombstone race | import_writer + cases_db | cross-layer | F-018 |
| F-021 batched updates | case_service + cases_db | cross-layer | F-021 |
| F-022 real version read | case_service + cases_db | cross-layer | F-022 |
| CLI-14 / CAS-01 compensating delete | case_service + file_manager | cross-layer | CLI-14、CAS-01 |
| F-011 staging heartbeat | upload_staging + cleanup_orphans | cross-cutting (mitigation) | F-011 |

## 8. Refactor Impact Analysis

### 8.1 Changing scheduler.run_protected_cycle
- Breaks BL integration (logic.run_check_cycle).
- Breaks circuit_breaker integration.
- Tests pinned (test_batch10_auth_error_breaker.py).

### 8.2 Changing case_service signature
- Breaks UI record_form.
- Breaks rpc_app whitelist.
- Tests pinned.

### 8.3 Changing import pipeline (any of 3 stages)
- Breaks UI import_wizard.
- Breaks rpc_app whitelist.
- Tests pinned (test_CR_01_atomic_import.py).

### 8.4 Changing notifier API
- Breaks main.py wiring.
- Breaks tray.show_balloon.

### 8.5 Changing upload_staging
- Breaks api_client (Communication).
- Breaks scheduler (cleanup_orphans).
- Breaks UI (Strategy B explicit).

### 8.6 Changing excel_exporter / ical_exporter
- Breaks UI export dialogs.

### 8.7 Changing file_manager
- Breaks case_service.
- Breaks scheduler purge_deletions + cleanup_orphaned_folders.
- Breaks UI common_actions.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً (consumer pattern)

- main.py = single orchestration point.
- UI = consumer pattern via direct service calls (proxied في client mode).
- BL = scheduler-orchestrated (logic.run_check_cycle).
- DB = consumed by services (atomic transactions، scope-aware).
- Server = whitelists services.
- Communication = uses upload_staging + scheduler heartbeat.
- Tests = pinning critical invariants.

### 9.2 ما لا يَنتقل بشكله الحالي

- scheduler → tray UI direct call.
- scheduler → rpc_app heartbeat coupling.
- import_writer → database Engine direct access.
- import_writer → settings_db (IMPORT_BATCH_SIZE etc.).
- Hardcoded service surface (in rpc_app whitelist + api_client proxy).
- Mixed concerns within single files.

### 9.3 ما هو غير مَحسوم في current

- شَكل الـ orchestration (main.py vs container vs DI).
- شَكل الـ scheduler integration (in-process vs separate worker).
- شَكل الـ notifier dispatch (modal vs toast vs push).
- شَكل الـ import pipeline (3-stage vs streaming).
- شَكل الـ export dispatch (sync vs async).
- شَكل الـ file management (per-case folder vs object storage).
- هل services يَكونون standalone microservices أم modules؟
- هل HA setup يَدْعَم multiple schedulers؟
