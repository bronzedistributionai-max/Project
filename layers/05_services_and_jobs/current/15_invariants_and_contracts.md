# 15 — Invariants & Cross-Layer Contracts

## 1. الغرض

تَوصيف الـ invariants التي تَمرّ عبر Services & Jobs + cross-layer contracts (مَن يَملك ماذا).

## 2. Service-owned Invariants

### 2.1 Atomic Import (CR-01)
**Owner**: import_writer.
**Behavior**: single BEGIN IMMEDIATE wraps ALL batches. failure = ROLLBACK + nothing written.
**Tripwire**: per-batch transaction = anti-pattern.

### 2.2 Backup Before Transaction (F-38)
**Owner**: import_writer.
**Behavior**: two-layer fallback (primary + %TEMP%). BackupRequiredError لو both fail.
**Cross-layer**: emits BACKUP_FALLBACK_USED event.

### 2.3 Generation Guard (F-017 / IMP-02)
**Owner**: shared between import_validator + import_writer + column_meta_db.
**Behavior**: validator captures (mapping، generation) atomic. writer verifies generation == report.cache_generation. mismatch → abort.
**Tripwire**: silently using stale snapshot = data corruption.

### 2.4 Tombstone Race Protection (F-018)
**Owner**: shared between import_writer + cases_db.
**Behavior**: `AND deleted_at IS NULL` على UPDATE. soft-deleted rows skipped.

### 2.5 Frozen Column Order (F-013)
**Owner**: import_writer.
**Behavior**: dict iteration order frozen once. column/value lists لا تَدْرِف.

### 2.6 Row Number Stability (F-21)
**Owner**: import_validator.
**Behavior**: `_row_num` pre-stamped. survives re-validation على filtered subsets.

### 2.7 Origin Namespace (F-30)
**Owner**: import_validator.
**Behavior**: per-row sentinels namespaced 'existing' vs 'incoming'. لا collision.

### 2.8 Scope-Aware Pipeline (F-005)
**Owner**: shared between case_service + import pipeline + column_meta_db.
**Behavior**: essential roles + duplicate keys + metadata read from TARGET workspace.

### 2.9 Atomic File Staging (Phase 4)
**Owner**: upload_staging.
**Behavior**: `.inprogress_<uuid>` → write marker → rename. لا window يَكون فيه final dir بدون marker.

### 2.10 Heartbeat-Protected Lock Marker (F-011)
**Owner**: upload_staging.
**Behavior**: 60s mtime bump. cleanup_orphans Category-2 لا يَنتهك uploads نشطة.
**KNOWN LIMITATION**: heartbeat = MITIGATION، NOT correctness invariant.
**Tripwire**: any alternative uploader MUST inherit heartbeat.

### 2.11 Wall-Clock + Grace + Flag (F-009)
**Owner**: upload_staging.
**Behavior**: `_promotion_done` Event distinguishes "rename never happened" vs "rename succeeded after timeout".

### 2.12 Atomic Copy + Replace + Retry (multi-service)
**Owners**: file_manager (CLI-12 + BUG-07 + FM-02)، excel_exporter، ical_exporter.
**Behavior**: tmp + os.replace + retry على PermissionError.

### 2.13 SMB Transient Retry (multi-service)
**Owners**: file_manager (Issue 016)، upload_staging (UPLD-02 Step 3).
**Behavior**: 3 attempts × exponential backoff على PermissionError.

### 2.14 Folder Cache + Invalidation (FM-01 + FB-002)
**Owner**: file_manager.
**Behavior**: avoid SMB mkdir round-trips. invalidate على delete.

### 2.15 Bounded Probe (Batch 08 / Snake.md 7.21)
**Owner**: file_manager.
**Behavior**: foo_1..foo_5 sequential then uuid. O(1) duplicate handling.

### 2.16 5-min Age Guard (F-028)
**Owner**: file_manager.
**Behavior**: cleanup_orphaned_folders skips folders < 5 min old. avoid race مع concurrent insert.

### 2.17 Filename Sanitization (Batch 08 / Snake.md 7.1+7.2+7.3)
**Owners**: file_manager + upload_staging (via path_safety).
**Behavior**: Windows reserved + traversal + ADS attacks blocked.

### 2.18 Compensating Delete (CLI-14 / CAS-01)
**Owner**: case_service.
**Behavior**: file copy succeeds + DB update fails → orphan files deleted. surface failures في warnings.

### 2.19 Batched File Column Writes (F-21)
**Owner**: case_service.
**Behavior**: all file specs → single update_case. لا OCC retry per file.

### 2.20 Real Version Read (F-22)
**Owner**: case_service.
**Behavior**: read version من inserted row. لا hardcode 1.

### 2.21 File-Spec Chain Version Threading (CR-3)
**Owner**: case_service.
**Behavior**: each file write returns new version. next iteration uses fresh version.

### 2.22 Auto-Clear Deadline (CLI-07)
**Owner**: case_service.
**Behavior**: لو `exp_date_is_na=True` → deadline field auto-cleared. لا inconsistent case.

### 2.23 Singleton Notification (F-001 + CLI-13 + NTF-02)
**Owner**: notifier.
**Behavior**: sentinel pattern + finished.connect ordering + rollback.

### 2.24 Main-Thread QDialog (G-7)
**Owner**: notifier.
**Behavior**: QDialog creation MUST be main thread.

### 2.25 Per-PC Opt-Out (R3-6)
**Owner**: notifier + local_settings.
**Behavior**: notifications_enabled_on_this_pc=False mutes show().

### 2.26 Per-Row Scope Resolution (F-006)
**Owner**: notifier.
**Behavior**: cross-workspace cases → dynamic column mapping per scope.

### 2.27 Circuit Breaker State Machine
**Owner**: circuit_breaker (Reliability primitive).
**Behavior**: 3-state (CLOSED↔OPEN↔HALF_OPEN) + CB-01 invariant + dual-clock + H-3 atomic snapshot.

### 2.28 Auth Error Bypass (Batch 10)
**Owner**: scheduler.
**Behavior**: AuthenticationError لا تُحْسَب كـ breaker failure.

### 2.29 F-31 Lock Snapshot (scheduler)
**Owner**: scheduler.
**Behavior**: snapshot lock locally per cycle. concurrent stop()/init() rebinding آمن.

### 2.30 Atomic Quarantine Purge (Patch 1 #20 + Batch 07 / Snake.md 6.14)
**Owner**: scheduler + cases_db + file_manager.
**Behavior**: write_lock holds across DB purge AND folder delete.
**Cross-layer guarantee**.

### 2.31 F-014 Reconciliation
**Owner**: scheduler + file_manager + cases_db.
**Behavior**: post-purge audit AUDIT_LOG_FAILURE for stuck folders.

### 2.32 Disk Threshold State Machine (error.md #28)
**Owner**: scheduler.
**Behavior**: 20% WARN / 5% CRITICAL. CRITICAL re-emits every tick.

### 2.33 Per-Day Notify Startup Dedup (Batch 07 / Snake.md 6.10)
**Owner**: scheduler + settings_db.
**Behavior**: latches date NOW قبل firing. restart-storm safe.

### 2.34 Suspend Detection + Catch-up (Batch 07 / Snake.md 6.8 + CLI-05)
**Owner**: scheduler.
**Behavior**: monotonic gap > 7260s → one-shot DATE job (NOT inline).

### 2.35 RFC 5545 Compliance (ical_exporter)
**Owner**: ical_exporter.
**Behavior**: CRLF + byte-fold + escape + UTF-8 boundary.

### 2.36 Stable iCal UID (ICAL-01 + Batch 08 / Snake.md 7.8)
**Owner**: ical_exporter.
**Behavior**: scope + content hash. restore-from-backup + auto-increment ID reuse safe.

### 2.37 Local-Today Comparison (CLI-08)
**Owner**: ical_exporter.
**Behavior**: deadline >= local today (NOT UTC). avoids timezone off-by-one.

### 2.38 Formula-Injection Defense (excel_exporter)
**Owner**: excel_exporter.
**Behavior**: invisible-prefix normalization (Batch 08 / Snake.md 7.24) + leading whitespace strip (F-014) + ASC-01 widen + escape with `'`.

### 2.39 Display Order Preservation (EXP-01)
**Owner**: excel_exporter.
**Behavior**: respects column_meta_db.display_order.

### 2.40 Memory Budget + xlsx-Bomb Defense (CLI-10)
**Owner**: excel_importer.
**Behavior**: lightweight row-count probe BEFORE pd.read_excel. 500 MB budget.

### 2.41 Formula Scrubbing (F-37)
**Owner**: excel_importer.
**Behavior**: unevaluated formula strings → None + log + optional UI surface.

### 2.42 KNOWN: Cached Formula Values Accepted (F-37b deferred)
**Owner**: excel_importer.
**Behavior**: cached formula values (numeric) accepted silently. potential semantic corruption.

### 2.43 File Handle Release (F-09 / CLI-09)
**Owner**: excel_importer.
**Behavior**: open with 'rb' context. releases OS lock على exception.

### 2.44 Backup WAL Contract (R3-5)
**Owner**: scheduler + database.
**Behavior**: WAL Connection.backup() لا يَتَطَلَّب write_lock.
**Tripwire**: backup MUST NOT acquire write_lock.

### 2.45 UTC Backup Filenames (Issue 012)
**Owner**: scheduler.
**Behavior**: DST fall-back لا يَخلق duplicate filenames.

### 2.46 Secondary Backup (R4-14)
**Owner**: scheduler + app_config.
**Behavior**: copy validated backup إلى configurable secondary path.

### 2.47 F-015 Backup Timeout 120s
**Owner**: scheduler.
**Behavior**: slow share لا يُسَبِّب "database is locked".

### 2.48 F-003 Backup Connection Close
**Owner**: scheduler.
**Behavior**: explicit try/finally close.

### 2.49 CLI-15 Explicit Local TZ
**Owner**: scheduler.
**Behavior**: midnight cron fires at local-wall-clock regardless of TZ change.

### 2.50 Reschedule Budget + Decay (Batch 07 / Snake.md 6.17)
**Owner**: scheduler.
**Behavior**: 5 reschedules max. decay 1/hour. backward time clamp.

## 3. Cross-Layer Contracts (مُلكية مُتَّقاسَمة)

| Contract | Owners | Communication / Service Role |
|----------|--------|------------------------------|
| Lock ordering write_lock → cycle_lock → ... (F-001 / F-6) | cross-cutting + Repository | scheduler + import_writer يَلتزمون |
| All-or-nothing mark_notified_batch (F-011 BL) | Repository (cases_db) | scheduler يَعتمد |
| Reset chain ordering (atomic_reset_notified → reset_dead_letter) | Repository + BL | scheduler publishes MIDNIGHT_RESET، main thread executes (F-12) |
| Threshold cache shared (M-01) | Repository + Domain | scheduler indirect via logic.run_check_cycle |
| Persist-first change_log (error.md #23) | Engine + Communication | scheduler emits R5-4 heartbeat |
| MIDNIGHT_RESET_REQUESTED main-thread (F-12) | cross-cutting + main thread executor | scheduler publishes |
| R5-4 heartbeat scheduler→rpc_app | cross-layer (Service + Communication) | shared ownership |
| R3-5 backup write_lock prohibition | scheduler + DB | scheduler tripwire |
| F-014 reconciliation | scheduler + file_manager + cases_db | cross-service coordination |
| Patch 1 #20 atomic purge | scheduler + cases_db + file_manager | cross-service coordination |
| F-017 generation guard | column_meta_db + import_validator + import_writer | cross-cutting |
| F-018 tombstone race | cases_db + import_writer | cross-layer |
| F-021 batched updates | case_service + cases_db | cross-layer |
| F-022 real version read | case_service + cases_db | cross-layer |
| CLI-14 / CAS-01 compensating delete | case_service + file_manager | cross-service |
| F-011 staging heartbeat (mitigation) | upload_staging + cleanup | cross-cutting tripwire |
| Cycle protection breaker | scheduler + circuit_breaker + BL (logic) | cross-layer |
| Caller publishes IMPORT_COMPLETED | import_writer + caller | cross-layer (KNOWN LIMITATION) |
| F-006 per-row scope resolution | notifier + column_meta_db | cross-layer |
| Tray balloon dispatch | scheduler + tray (UI) | cross-layer (boundary violation) |

## 4. Behavioral Flows (Multi-Service)

### 4.1 Notification Flow

```
scheduler.run_protected_cycle (interval CHECK_INTERVAL)
  │
  ▼
breaker.snapshot_and_try_reset (H-3)
  │
  ▼
acquire _run_cycle_lock (F-31 snapshotted)
  │
  ▼
logic.run_check_cycle(notification_queue)
  │
  ▼
queue.put(case)  [BL produces، Service consumes]
  │
  ▼
main thread reads queue → notifier.show(candidates)
  │
  ▼
QDialog (singleton, F-001 sentinel)
  │
  ┌───┴───┐
  ▼       ▼
"Dismiss" "View Details"
  │       │
  ▼       ▼
history_db.log + finished signal + callback
```

### 4.2 Import Flow

```
UI import wizard
  │
  ▼
excel_importer.read_file(path) [Stage 1: read + clean]
  │
  ▼
import_validator.validate(rows, scope) [Stage 2: classify + dedup + atomic snapshot]
  │
  ▼
ImportReport (with snapshot + generation)
  │
  ▼
UI shows preview + fixable items
  │
  ▼
UI confirms (or cancel)
  │
  ▼
import_writer.write(report, on_duplicate, progress, cancel, scope) [Stage 3: atomic write]
  ├── reject لو fixable_items (F-020)
  ├── backup BEFORE transaction (F-38)
  ├── BEGIN IMMEDIATE (CR-01)
  ├── verify generation (F-017 / IMP-02)
  ├── batch loop (cancel check + progress)
  ├── COMMIT
  └── deferred column_meta updates (H-6 + IW-01)
  │
  ▼
WriteResult (inserted، updated، skipped، statuses_added، backup_path)
  │
  ▼
caller publishes Events.IMPORT_COMPLETED (NOT in writer, KNOWN LIMITATION)
```

### 4.3 Case Save Flow

```
UI record_form
  │
  ▼
case_service.create_case(fields, file_specs, general_files, scope)
  │
  ├── cases_db.insert_case(scope) → case_id, version
  ├── F-22: read real version from inserted row
  ├── file_specs loop:
  │     ├── upload_staging.stage_for_upload (لو remote/SMB)
  │     ├── file_manager.copy_logo / copy_attachment
  │     └── pending_updates[col] = filename
  ├── general_files loop:
  │     └── file_manager.copy_files
  ├── F-21: batched cases_db.update_case(pending_updates)
  ├── history_db.log(INSERT) [best-effort]
  ├── event_bus.publish(CASE_ADDED) [best-effort]
  │
  ├── على DB update failure (CLI-14 / CAS-01):
  │     ├── compensating delete of staged files
  │     └── surface remaining في warnings
  │
  ▼
SaveResult(case_id, version, file_warnings)
```

### 4.4 Background Maintenance Flow (daily)

```
scheduler:
  │
  ├── auto_backup (6h):
  │     ├── WAL Connection.backup() [R3-5: لا write_lock]
  │     ├── F-015 120s timeout
  │     ├── F-003 explicit close
  │     ├── Issue 012 UTC stamp
  │     ├── R4-14 secondary backup copy
  │     └── R7-2 cleanup_backups (retention)
  │
  ├── staging_cleanup (24h):
  │     └── upload_staging.cleanup_orphans() [Cat 1 + Cat 2]
  │
  ├── change_log_heartbeat (5min):
  │     └── rpc_app.record_change('heartbeat') [R5-4 cross-layer]
  │
  ├── db_optimize (7d):
  │     └── database.optimize_database()
  │
  ├── history_cleanup (24h):
  │     ├── history_db.cleanup_old_records (under write_lock)
  │     └── publish HISTORY_CLEANED [error.md #26]
  │
  ├── purge_deletions (24h):
  │     ├── BEGIN write_lock:
  │     │     ├── cases_db.purge_old_deletions(retention=30)
  │     │     └── file_manager.delete_case_folder(...) [Patch 1 #20]
  │     ├── F-014 reconciliation (post-lock):
  │     │     ├── cases_db.get_all_ids_including_tombstoned
  │     │     ├── file_manager.cleanup_orphaned_folders [F-028]
  │     │     └── audit AUDIT_LOG_FAILURE for stuck
  │     └── publish DELETIONS_PURGED
  │
  ├── disk_usage_check (24h):
  │     ├── 20% WARN / 5% CRITICAL [error.md #28]
  │     └── publish DB_HEALTH_DEGRADED على transition
  │
  ├── health_check (60min):
  │     ├── suspend detect (gap > 7260s)
  │     └── one-shot DATE job catch-up [CLI-05]
  │
  └── midnight_reset (cron 00:05 local):
        ├── publish MIDNIGHT_RESET_REQUESTED
        └── main thread → cases_db.atomic_reset_notified [F-12]
```

## 5. Known Limitations (with Tripwires)

### 5.1 Heartbeat-as-mitigation (F-011 upload_staging)
- KNOWN LIMITATION + tripwire.
- worst-case = pre-fix behavior.
- any alternative uploader MUST inherit heartbeat.

### 5.2 Cached formula values silently accepted (F-37b)
- deferred fix.
- semantic corruption risk لو operators rely على stale cached values.

### 5.3 AUDIT_LOG_FAILURE no dedup (scheduler purge_deletions)
- KNOWN LIMITATION.
- re-emits daily.
- TRIPWIRE: 7+ consecutive cycles same folder → revisit.

### 5.4 IMPORT_COMPLETED published by caller، not writer
- KNOWN LIMITATION.
- cross-layer hidden contract.

### 5.5 Atomic snapshot fallback availability (import_validator)
- chooses AVAILABILITY over fail-fast.
- TRIPWIRE: لو metadata churn causes data loss → flip to raise.

### 5.6 date_fields not part of atomic snapshot (import_validator)
- TRIPWIRE: لو imports report "wrong date format" → extend snapshot.

### 5.7 Non-English Windows credential detection (upload_staging)
- text-matching fallback English-only.
- TRIPWIRE: non-English locales → add localized strings.

### 5.8 Programming errors absorbed in QThread (upload_staging)
- TypeError / ValueError / AttributeError → UNKNOWN.
- prevents UI hang لكن hides real bugs.

### 5.9 case_id never reused assumption (file_manager)
- AUTOINCREMENT never reuses في normal operation.
- future schema change قد يَنتهك.

### 5.10 TOCTOU symlink check (file_manager)
- accepted لـ single-user desktop.
- unsafe على network storage.

## 6. ملاحظات للمستقبل

كل invariant + contract في هذا التقرير يَنتقل سلوكياً. الـ implementations تُحَسَّم في `future/`. لكن:

- المالك النهائي لكل cross-layer contract يَجِب أن يَكون مُحَدَّداً.
- الـ tripwires يَنتقلون كـ documented constraints.
- الـ KNOWN LIMITATIONs يَنتقلون كـ explicit gaps.
- الـ behavioral flows يَنتقلون كـ guarantees، لا كـ implementation recipes.
