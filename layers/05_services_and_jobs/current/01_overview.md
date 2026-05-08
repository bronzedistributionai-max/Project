# 01 — نظرة عامة على Services & Jobs

## 1. الغرض

طبقة Services & Jobs تُنَفِّذ **العمليات المُرَكَّبة** التي تَتَجاوز call واحد على Repository:
- **scheduling** + **circuit-breaker-protected cycles** (scheduler).
- **notifications** (notifier — modal dialog، tray balloon).
- **import pipeline** (read → validate → atomic write).
- **export** (Excel، iCal).
- **file management** (per-case folders، attachments، SMB retry).
- **case CRUD orchestration** (create/update with file copy + history + events).
- **file staging** (cross-machine transfer، heartbeat-protected).

## 2. الفكرة الأساسية

### 2.1 Services = orchestration above Repository
Repository (cases_db etc.) يَعمل CRUD أساسي.
Services يَعمل **سلاسل** من الـ ops:
- case_service.create_case = insert + file copy + history + event publish.
- import_writer.write = backup + BEGIN IMMEDIATE + N batches + COMMIT + cleanup.
- scheduler.run_protected_cycle = breaker check + lock acquire + logic.run_check_cycle + breaker update.
- file_manager.copy_files = sanitize + size check + atomic copy + retry.

### 2.2 Jobs = scheduled background work
APScheduler-driven (server/standalone modes):
- 9 jobs: check_cycle، health_check، auto_backup، staging_cleanup، change_log_heartbeat، db_optimize، history_cleanup، purge_deletions، disk_usage_check.
- 1 cron: midnight_reset (00:05 local).
- 1 startup one-shot: NOTIFY_STARTUP (per-day dedup).

### 2.3 Services & Jobs = "the doing layer"
- Domain Logic (BL) يُقَرِّر "مَن مُسْتَحَق notification".
- Services & Jobs يُنَفِّذ الـ "متى" (scheduling) و الـ "كيف" (notification dispatch).

## 3. المَكونات الأساسية

### 3.1 Job Orchestration (scheduler + circuit_breaker)

```
APScheduler BackgroundScheduler (daemon)
        │
        ├── check_cycle        → run_protected_cycle → CircuitBreaker → logic.run_check_cycle
        ├── health_check       → suspend detection + threshold log
        ├── auto_backup        → WAL backup + UTC stamp + secondary copy
        ├── staging_cleanup    → upload_staging.cleanup_orphans
        ├── change_log_heartbeat → rpc_app.record_change('heartbeat')   [R5-4]
        ├── db_optimize        → database.optimize_database (VACUUM)
        ├── history_cleanup    → history_db.cleanup_old_records
        ├── purge_deletions    → cases_db.purge_old_deletions + folder delete + reconciliation
        ├── disk_usage_check   → warn/critical thresholds (20%/5%)
        └── midnight_reset     → publish MIDNIGHT_RESET_REQUESTED   [Batch 03 / Snake.md 6.3]
```

**Tiers**:
- Notification services: NOTIFY_STARTUP، MIDNIGHT_RESET_REQUESTED، CHECK_CYCLE.
- Background maintenance: AUTO_BACKUP، DB_OPTIMIZE، HISTORY_CLEANUP، PURGE_DELETIONS.
- Health/observability: HEALTH_CHECK، DISK_USAGE_CHECK، CHANGE_LOG_HEARTBEAT.
- File services: STAGING_CLEANUP.

### 3.2 Notifications (notifier)

```
logic.run_check_cycle → notification_queue.put(case)
                            │
                            ▼
                  scheduler tick reads queue
                            │
                            ▼
              notifier.show(candidates) [main thread only, G-7]
                            │
                            ▼
                       QDialog (singleton, F-001 sentinel)
                            │
                ┌───────────┴───────────┐
                ▼                       ▼
            "Dismiss" → log OK      "View Details" → log VIEWED + callback
                            │
                            ▼
                    history_db.log + finished signal
```

- **Singleton guard**: `_active_window` + `_active_window_lock` + sentinel pattern (F-001، NTF-02، CLI-13).
- **Main-thread invariant** (G-7): QDialog must be created on main thread.
- **Per-PC opt-out** (R3-6): `notifications_enabled_on_this_pc=False` mutes show().
- **Topmost flag relax** (F-033): 5s after show، wrap setWindowFlags في RuntimeError guard.

### 3.3 Case Service (multi-step Save)

```
case_service.create_case(fields, file_specs, general_files, scope)
        │
        ├── cases_db.insert_case(scope=scope) → case_id, version
        ├── file_specs loop:
        │     ├── upload_staging.stage_for_upload (لو remote)
        │     ├── file_manager.copy_logo / copy_attachment
        │     └── pending_updates[col] = filename
        ├── batched cases_db.update_case(pending_updates)   [F-21]
        ├── history_db.log(INSERT)
        ├── event_bus.publish(Events.CASE_ADDED)
        └── return SaveResult(case_id, version, file_warnings)
```

**Invariants**:
- DB row authoritative — file failure does NOT roll back row (intentional design).
- File-spec chain threads version forward (CR-3).
- Compensating delete على DB update failure (CLI-14 / CAS-01).
- F-21: batch all file column writes في single update_case (avoid OCC retries).
- F-22: read real version من inserted row (not hardcode 1).
- CLI-07: auto-clear deadline لو exp_date_is_na=True.

### 3.4 Import Pipeline (3 stages)

```
Stage 1: excel_importer.read_file(path)
  ├── _count_rows_lightweight → reject xlsx-bomb (CLI-10)
  ├── memory budget check (500 MB) → reject too-large (F-37 / CLI-10)
  ├── pandas.read_excel
  ├── _clean_value (NaN→None، formula→None، numpy→Python primitives)
  └── return list[dict]

Stage 2: import_validator.validate(rows, scope)
  ├── atomic snapshot: (mapping, generation) under cache_lock (F-017)
  ├── per-row classify: new / duplicate / invalid / fixable
  ├── duplicate key = (trademark, app_no, country) normalized (F-30 origin namespace)
  ├── status splitting (case-insensitive)
  ├── date parsing → fixable_items لو fail (CLI-21 surface placeholders)
  └── return ImportReport(new، duplicate، invalid، new_statuses، warnings، fixable_items، snapshot، generation)

Stage 3: import_writer.write(report, on_duplicate, progress, cancel, scope)
  ├── reject لو fixable_items present (F-020)
  ├── backup BEFORE transaction (F-38: primary + %TEMP% fallback)
  ├── BEGIN IMMEDIATE   [CR-01: entire import single transaction]
  │   ├── verify generation == report.cache_generation_at_capture (F-017 / IMP-02)
  │   ├── batch loop:
  │   │   ├── insert/update rows (F-018: AND deleted_at IS NULL)
  │   │   ├── new statuses (DEFAULT_STATUS_COLOR)
  │   │   ├── F-013: freeze dict iteration order
  │   │   ├── progress callback
  │   │   └── cancel check → ROLLBACK + return (0,0,0,0)
  │   └── COMMIT
  ├── deferred column_meta updates (H-6 + IW-01)
  ├── caller publishes Events.IMPORT_COMPLETED (NOT here — KNOWN LIMITATION)
  └── return WriteResult(inserted، updated، skipped، statuses_added، backup_path)
```

### 3.5 Exports

**Excel** (excel_exporter):
- `export_cases(path, cases?, scope?) → int`.
- Columns from column_meta_db.get_all(scope) (F-015).
- Computed columns appended (id، days_remaining، deadline_status، status_name، exp_date_is_na).
- Atomic: tmp + os.replace (CLI-11 vectorized widths، ASC-01 invisible-prefix sanitize).
- Retry على PermissionError (0.1s، 0.2s، 0.4s).

**iCal** (ical_exporter):
- RFC 5545 .ics.
- VEVENT per future deadline (>= local today، CLI-08).
- VALARM trigger -P1D (24h).
- UID = scope + content hash (Batch 08 / Snake.md 7.8 + ICAL-01).
- UTF-8 byte-fold (Batch 08 / Snake.md 7.7 + CLI-20).
- Atomic write (Batch 08 / Snake.md 7.6).

### 3.6 File Management (file_manager)

```
file_manager:
  ├── get_case_folder(case_id) → Path  [FM-01: cache + lock]
  ├── copy_files(case_id, paths) → (success, errors)
  │   ├── sanitize_user_filename (Batch 08 / Snake.md 7.1+7.2)
  │   ├── size check (50 MB)
  │   ├── path length check (240 chars headroom)
  │   ├── duplicate handling: foo_1..foo_5 then uuid (Batch 08 / Snake.md 7.21)
  │   └── atomic temp + os.replace + retry (FM-02)
  ├── copy_logo(case_id, src) → filename  [CLI-12 atomic]
  ├── copy_attachment(case_id, subfolder, src) → filename  [BUG-07 atomic]
  ├── delete_case_folder(case_id) → bool  [Batch 08 / Snake.md 7.11 verify gone + FB-002 cache invalidation]
  ├── cleanup_orphaned_folders(valid_ids) → (removed, failed)  [F-014 + F-028 5-min age guard]
  └── _unlink_with_smb_retry  [Issue 016: 3 attempts × 0.2/0.4/0.8s]
```

### 3.7 Upload Staging (file-transfer service، shared with Communication)

```
stage_for_upload(local_path):
  ├── sanitize_user_filename
  ├── mkdir .inprogress_<uuid>/  [Phase 4 atomic quarantine]
  ├── start heartbeat thread  [F-011: bump marker mtime every 60s]
  ├── write <uuid>.lock marker  [SMB retry × 3]
  ├── copy file
  ├── atomic rename .inprogress → final  [F-009 wall-clock + grace + flag]
  ├── stop heartbeat
  └── return server-local path

cleanup_orphans(max_age=3600):
  ├── Category 1: .inprogress_<uuid>/ older than 60s
  └── Category 2: <uuid>/ where marker mtime > max_age
```

> **Note**: heartbeat is **MITIGATION**، not correctness invariant (KNOWN LIMITATION، tripwire).

### 3.8 Circuit Breaker (touched-by، not owned)

> **Ownership**: Reliability primitive. Lives في `utils/circuit_breaker.py` (cross-cutting). scheduler يَستهلكه. Documented هنا لأن scheduler integration هو الـ primary use-case.

```
CLOSED ── 5 failures ──► OPEN ── 300s elapsed ──► HALF_OPEN ── success ──► CLOSED
                          ▲                                                    
                          └────────── failure ─────────────────────────────────
```

- CB-01 invariant: `count >= max ⇔ opened_at is not None`.
- Dual-clock (Batch 07 / Snake.md 6.18): wall + monotonic.
- H-3 atomic snapshot_and_try_reset.
- callbacks outside lock.
- Batch 10 AuthenticationError bypass (scheduler-side).

## 4. السلوكيات load-bearing الأساسية

### 4.1 F-31 lock snapshot (scheduler)
`_run_cycle_lock` snapshot locally per cycle. concurrent stop()/init() rebinding آمن.

### 4.2 CR-01 atomic import (import_writer)
single BEGIN IMMEDIATE wraps ALL batches. failure = ROLLBACK + nothing written.

### 4.3 F-017 / IMP-02 atomic snapshot + generation check (import_validator + import_writer)
mapping + generation captured under lock في validator. writer verifies generation==report.cache_generation. mismatch → abort.

### 4.4 F-018 hardening (import_writer)
AND deleted_at IS NULL على UPDATE. tombstone race blocked.

### 4.5 F-21 batched file column writes (case_service)
all file specs → single update_case. لا OCC retry per file.

### 4.6 F-22 real version read (case_service)
read version من inserted row. لا hardcode 1.

### 4.7 CR-3 file-spec chain version threading (case_service)
each file write returns new version. next iteration uses fresh version.

### 4.8 CLI-14 / CAS-01 compensating delete (case_service)
file copy succeeds + DB update fails → orphan files deleted. surface في warnings.

### 4.9 F-001 / NTF-02 / CLI-13 sentinel (notifier)
sentinel pattern closes TOCTOU على `_active_window`. finished.connect() BEFORE assignment.

### 4.10 G-7 main-thread invariant (notifier)
QDialog creation MUST be main thread.

### 4.11 F-006 per-row column resolution (notifier)
cross-workspace cases require dynamic column mapping per scope.

### 4.12 Phase 4 atomic quarantine (upload_staging)
`.inprogress_<uuid>` → write marker → rename. لا window يَكون فيه final dir بدون marker.

### 4.13 F-011 heartbeat-protected lock marker (upload_staging)
60s mtime bump. cleanup_orphans Category-2 لا يَنتهك uploads نشطة.

### 4.14 F-009 wall-clock + grace + flag (upload_staging)
`_promotion_done` Event distinguishes "rename never happened" vs "rename succeeded after timeout".

### 4.15 FM-01 folder cache (file_manager)
avoid redundant mkdir SMB round-trips. invalidate على delete (FB-002).

### 4.16 BUG-07 / CLI-12 / FM-02 atomic copy (file_manager)
.tmp + os.replace + retry. mid-copy failure لا يَحْطِم existing file.

### 4.17 Issue 016 SMB retry (file_manager)
3 attempts × 0.2/0.4/0.8s على PermissionError.

### 4.18 F-028 5-min age guard (file_manager)
cleanup_orphaned_folders skips folders < 5 min old. avoid race مع concurrent insert.

### 4.19 Batch 08 / Snake.md 7.21 bounded probe (file_manager)
foo_1..foo_5 sequential then uuid. O(1) instead of 999-step.

### 4.20 F-37 formula scrubbing (excel_importer)
formula strings (`="=...`) → None + log + optional formula_cells_out.

### 4.21 CLI-10 xlsx-bomb defense (excel_importer)
lightweight row-count probe BEFORE pd.read_excel. memory budget 500 MB.

### 4.22 F-09 / CLI-09 file handle pattern (excel_importer)
open with 'rb' context. releases OS lock على exception.

### 4.23 F-005 scope-aware (import pipeline + case_service)
essential roles + duplicate keys + metadata read from TARGET workspace.

### 4.24 F-30 origin namespace (import_validator)
'existing' vs 'incoming' per-row sentinels. لا collision under concurrent row additions.

### 4.25 F-21 _row_num pre-stamp (import_validator)
preserve original Excel row numbers across re-validations on filtered subsets.

### 4.26 CLI-21 placeholder surface (import_validator)
'TBD'، 'pending'، 'N/A' → user-visible "interpreted as empty" notice.

### 4.27 F-038 backup two-layer (import_writer)
primary BACKUPS_DIR + %TEMP% fallback. fail-fast on both. non-blocking event على fallback use.

### 4.28 H-6 deferred column_meta (import_writer)
column type updates applied AFTER commit. prevents stale metadata على failed/cancelled import.

### 4.29 Batch 08 / Snake.md 7.24 + ASC-01 + F-014 (excel_exporter)
formula-injection defense: invisible Unicode prefixes mapped to None قبل formula check.

### 4.30 EXP-01 sort by display_order (excel_exporter)
respects user-customized column ordering.

### 4.31 ICAL-01 + Batch 08 / Snake.md 7.7 + 7.8 (ical_exporter)
UID = scope + content hash. UTF-8 byte-fold. CRLF + RFC 5545 escape.

### 4.32 CLI-08 local-today comparison (ical_exporter)
deadline >= local today (not UTC). avoids timezone off-by-one.

### 4.33 R3-5 backup write_lock prohibition (scheduler)
WAL Connection.backup() لا يَتَطَلَّب write_lock. tripwire documented.

### 4.34 R5-4 change_log heartbeat (scheduler)
5-min interval advances `_change_seq`. confirms writer alive للـ clients.

### 4.35 R4-14 secondary backup (scheduler)
copy validated backup إلى configured secondary path. cascading retention.

### 4.36 Patch 1 #20 + Batch 07 / Snake.md 6.14 atomic purge (scheduler)
write_lock holds across BOTH DB purge AND folder delete. F-014 reconciliation post-lock.

### 4.37 error.md #28 disk thresholds (scheduler)
20% WARN / 5% CRITICAL. CRITICAL re-emits every tick.

### 4.38 CLI-15 explicit localzone (scheduler)
midnight cron fires at local-wall-clock regardless of TZ change.

### 4.39 CLI-05 catch-up DATE job (scheduler)
suspend-detect → one-shot date job (not inline). avoids executor slot competition.

### 4.40 Batch 10 AuthenticationError bypass (scheduler)
permanent config error لا تُحْسَب كـ breaker failure.

## 5. الـ 3 Modes — تَفصيل

### 5.1 standalone
- scheduler runs locally.
- notifier shows على main thread.
- import/export run locally.
- file_manager + upload_staging (no-op pass-through).

### 5.2 server
- scheduler runs على server.
- import_writer + case_service مَستهلكون عبر RPC من client.
- notifier NOT shown (server has no UI).
- upload_staging server-side cleanup_orphans active.

### 5.3 client
- scheduler NOT running locally (server-side فقط).
- notifier NOT shown locally — clients يُلَقَّون updates عبر change_listener.
- import/export run remotely via RPC.
- upload_staging client-side stages files قبل RPC.

## 6. ما يَنتقل سلوكياً (preview)

> التَفاصيل في 20. مُجَرَّد preview:

- 9-job topology + circuit breaker integration.
- Atomic import (CR-01) + backup (F-38) + generation guard (F-017).
- Atomic file staging + heartbeat protection.
- Atomic case CRUD (F-21 batched + CR-3 chain + CLI-14 compensating).
- Modal notification singleton (F-001 sentinel).
- Excel + iCal atomic exports.
- Per-case folder cache + SMB retry + bounded probe.
- ~80 historical fixes encoded.

## 7. ما لا يَنتقل بشكله الحالي (preview)

> التَفاصيل في 20:

- 4 monolithic services files (~5,400 lines combined).
- Module-level globals.
- Scheduler-tray UI direct call.
- Scheduler-rpc_app heartbeat coupling.
- 12+ hardcoded thresholds.
- F-37b (cached formula values silently accepted).
- AUDIT_LOG_FAILURE no dedup.
- F-011 heartbeat-as-mitigation tripwire.
