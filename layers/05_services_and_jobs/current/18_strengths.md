# 18 — Strengths (Services & Jobs)

## 1. الغرض

ما الذي يَعمل بشكل صحيح في Services & Jobs ويَستحق الحفاظ عليه كسلوك أو ضمان (لا كتنفيذ).

## 2. السلوكيات والضمانات Load-bearing

### 2.1 Job topology (9 jobs + cron + one-shot)
- check_cycle، health_check، auto_backup، staging_cleanup، change_log_heartbeat، db_optimize، history_cleanup، purge_deletions، disk_usage_check.
- midnight_reset cron (00:05 local).
- NOTIFY_STARTUP one-shot (per-day dedup).
- Tier-categorized: notification / maintenance / health-observability / file-service.

### 2.2 F-31 Lock snapshot pattern (scheduler)
snapshot lock locally per cycle. concurrent stop()/init() rebinding آمن.

### 2.3 F-31b Refuse re-init while running
prevents global rebind underneath active worker.

### 2.4 CLI-18 Replace lock on init
lingering hold from previous lifecycle لا يَستارفي first tick.

### 2.5 H-3 Atomic snapshot_and_try_reset
TOCTOU في was_open + try_reset مَحظور.

### 2.6 Batch 10 AuthenticationError bypass
revoked token لا يَفتح circuit breaker.

### 2.7 Reschedule budget + decay (Batch 07 / Snake.md 6.17)
5 reschedules max + decay 1/hour. backward time clamp.

### 2.8 NOTIFY_STARTUP per-day dedup (Batch 07 / Snake.md 6.10)
latches date NOW قبل firing. restart-storm safe.

### 2.9 CLI-15 explicit localzone
midnight cron fires at local-wall-clock regardless of TZ change.

### 2.10 Suspend detection + DATE catch-up (Batch 07 / Snake.md 6.8 + CLI-05)
gap > 7260s → one-shot DATE job (NOT inline).

### 2.11 Sentry forwarding (Batch 07 / Snake.md 6.7)
APScheduler local except → capture_exception explicitly.

### 2.12 Backup WAL contract (R3-5)
WAL Connection.backup() لا يَتَطَلَّب write_lock. tripwire documented.

### 2.13 F-015 backup 120s timeout
slow share لا يُسَبِّب "database is locked".

### 2.14 F-003 backup connection close
explicit try/finally close.

### 2.15 Issue 012 UTC backup filenames
DST fall-back لا يَخلق duplicate filenames.

### 2.16 R4-14 secondary backup
configurable secondary path + cascading retention.

### 2.17 R7-2 backup_retention_count
configurable from app_config.

### 2.18 F-38 two-layer backup (import_writer)
primary BACKUPS_DIR + %TEMP% fallback. BackupRequiredError لو both fail. non-blocking event على fallback use.

### 2.19 Patch 1 #20 + Batch 07 / Snake.md 6.14 atomic purge
write_lock holds across DB purge AND folder delete. concurrent undelete blocked.

### 2.20 F-014 reconciliation
post-purge audit AUDIT_LOG_FAILURE for stuck folders.

### 2.21 error.md #28 disk threshold state machine
20% WARN / 5% CRITICAL. transition events. CRITICAL re-emits every tick.

### 2.22 R5-4 change_log heartbeat
5-min interval advances cursor. confirms writer alive.

### 2.23 F-002 / F-019 misfire grace alignment
align grace + minimum 300s.

### 2.24 daemon=True scheduler
auto-cleanup على process exit.

### 2.25 max_instances=1 + non-blocking lock (Batch 07 / Snake.md 6.9)
concurrent interval + startup-one-shot لا يُسَبِّبون double-cycle.

### 2.26 Circuit Breaker 3-state machine
CLOSED ↔ OPEN ↔ HALF_OPEN. 5 failures + 300s cooldown.

### 2.27 CB-01 invariant
count >= max ⇔ opened_at is not None. consistent state always.

### 2.28 Dual-clock (Batch 07 / Snake.md 6.18)
wall + monotonic. VM suspend resilient.

### 2.29 NTP backward step clamp (analysis/004)
max(0, ...) elapsed.

### 2.30 Callbacks outside lock
لا deadlock مع callback subsystems.

### 2.31 F-31b distinct reset()
reset() = hard clear. record_success() = operational recovery.

### 2.32 F-001 notifier singleton sentinel
TOCTOU على _active_window حُلَّ.

### 2.33 NTF-02 finished.connect ordering
connect BEFORE _active_window assignment.

### 2.34 CLI-13 sentinel rollback
failed show() لا يَترك _active_window في sentinel state.

### 2.35 G-7 main-thread QDialog
QDialog creation MUST be main thread.

### 2.36 R3-6 per-PC opt-out
notifications_enabled_on_this_pc=False mutes show().

### 2.37 LO-7 view_details guard
missing callback → log + skip.

### 2.38 F-006 per-row scope resolution
cross-workspace cases → dynamic column mapping.

### 2.39 F-007 destroyed-widget guard
late click على dialog مَحذوف لا يُحَطِّم.

### 2.40 F-033 setWindowFlags re-entrancy
wrap في RuntimeError guard.

### 2.41 BaseWindow inheritance forbidden (notifier)
tripwire documented. multi-notification flow protected.

### 2.42 F-22 real version read (case_service)
لا OCC retry storm على first update.

### 2.43 F-21 batched file column writes (case_service)
all file specs → single update_case.

### 2.44 CR-3 file-spec chain version threading
version threaded forward — fresh per iteration.

### 2.45 CLI-07 auto-clear deadline
لو exp_date_is_na=True → deadline auto-cleared.

### 2.46 F-008 column meta fallback (case_service + notifier)
hardcoded fallback على exception.

### 2.47 CLI-14 / CAS-01 compensating delete
file copy succeeds + DB update fails → orphan files deleted. surface failures.

### 2.48 History/event best-effort (case_service)
save لا يَفشل لو history/event fails.

### 2.49 case_service no module-level globals
clean. role model.

### 2.50 CR-01 atomic import (import_writer)
single BEGIN IMMEDIATE wraps ALL batches.

### 2.51 F-005 scope-aware pipeline
essential roles + duplicate keys + metadata read from TARGET workspace.

### 2.52 F-013 frozen column order
list(values.keys()) frozen — لا drift.

### 2.53 F-015 control char rejection
NULL bytes blocked.

### 2.54 F-017 / IMP-02 generation guard
writer verifies generation == report.cache_generation.

### 2.55 F-018 tombstone race
AND deleted_at IS NULL.

### 2.56 F-020 fixable items guard
refuse import + surface dropped status names.

### 2.57 ME-4 re-SELECT after INSERT OR IGNORE
status_id correct regardless of lastrowid behavior.

### 2.58 H-6 / IW-01 deferred column_meta
apply AFTER commit. zero-row commit still persists.

### 2.59 Cancel = ROLLBACK
cancelled import returns (0,0,0,0).

### 2.60 FTS5 trigger retry once
auto-rebuild + retry.

### 2.61 F-017 atomic snapshot (validator)
mapping + generation captured under ONE lock.

### 2.62 F-21 _row_num pre-stamp (validator)
preserve row numbers across re-validations.

### 2.63 F-30 origin namespace
'existing' vs 'incoming' prevent collision.

### 2.64 G-4 tuple shape consistency
sentinel matches normal key shape.

### 2.65 CLI-21 placeholder surface
'TBD'، 'pending'، 'N/A' interpreted as empty + user notice.

### 2.66 import_validator no DB writes
pure validation. role model.

### 2.67 CLI-10 xlsx-bomb defense
lightweight row-count probe BEFORE pd.read_excel.

### 2.68 F-37 formula scrubbing
unevaluated formulas → None + log + optional UI surface.

### 2.69 F-09 / CLI-09 file handle release
open with 'rb' context.

### 2.70 excel_importer ZERO project imports
pandas + openpyxl only. role model.

### 2.71 EXP-01 sort by display_order (excel_exporter)
respects column_meta_db.display_order.

### 2.72 F-015 column meta source (excel_exporter)
build columns from column_meta_db (not hardcoded).

### 2.73 Batch 08 / Snake.md 7.24 + ASC-01 + F-014 formula injection defense
invisible-prefix normalization + leading whitespace strip.

### 2.74 CLI-11 vectorized column widths
O(N+M) instead of O(N*M).

### 2.75 Excel exporter atomic write
tmp + os.replace + retry.

### 2.76 Excel exporter round-trip safe
column headers match excel_importer.

### 2.77 Batch 08 / Snake.md 7.7 RFC 5545 byte-fold (ical_exporter)
UTF-8 boundary. Arabic / CJK content safe.

### 2.78 CLI-20 pathological fold fallback
errors='replace'.

### 2.79 ICAL-01 + Batch 08 / Snake.md 7.8 stable UID
scope + content hash. restore-from-backup safe.

### 2.80 CLI-08 local-today comparison
deadline >= local today (not UTC).

### 2.81 Batch 08 / Snake.md 7.6 atomic .ics write retry
3-attempt retry.

### 2.82 Pre-M6 fallback (ical_exporter)
backwards compat لـ rows lacking created_at.

### 2.83 ical_exporter privacy
لا PII beyond trademark + country.

### 2.84 FM-01 folder cache (file_manager)
SMB serialization bottleneck removed.

### 2.85 FB-002 cache invalidation
delete + re-create case_id consistent.

### 2.86 Issue 011 case-insensitive cache key
Windows case-insensitive FS support.

### 2.87 Issue 016 SMB retry
3-attempt × exponential backoff.

### 2.88 CLI-12 / BUG-07 / FM-02 atomic copy
mid-copy failure لا يُحَطِّم existing file.

### 2.89 BUG-08 path containment
directory boundary check (not startswith).

### 2.90 Batch 08 / Snake.md 7.1+7.2 filename sanitization
Windows reserved + traversal + ADS attacks blocked.

### 2.91 Batch 08 / Snake.md 7.21 bounded probe
foo_1..foo_5 sequential then uuid. O(1) instead of 999-step.

### 2.92 F-14 file count limit
50 files per case bounded.

### 2.93 F-028 5-min age guard
cleanup_orphaned_folders skips folders < 5 min old.

### 2.94 Batch 08 / Snake.md 7.22 ctime preference
file changes داخل folder لا يُؤَخِّر cleanup.

### 2.95 Batch 08 / Snake.md 7.11 verify folder gone
oplock can leave dir on disk despite rmtree.

### 2.96 file_manager no DB
pure file ops. role model.

### 2.97 Phase 4 atomic quarantine (upload_staging)
لا window يَكون فيه final dir بدون marker.

### 2.98 F-011 heartbeat-protected lock marker
60s mtime bump (mitigation, tripwire-protected).

### 2.99 F-009 wall-clock + grace + flag
distinguishes "rename never happened" vs "rename succeeded after timeout".

### 2.100 UPLD-02 SMB transient retry + pending orphans + age-gate
absorbs AV oplock + drains stuck orphans + avoids racing in-flight rename.

### 2.101 F-010 bounded recovery probe
1s budget. لا cascading hangs.

### 2.102 Stat-based existence (2026-04-23 A+D-lite)
SMB auth errors classified correctly.

### 2.103 Two-phase probe + classified exceptions
ShareUnreachable / NotFound / SubfolderMissing / ProbeHang / UNCAuth.

### 2.104 Async cleanup pool
GUI cleanup non-blocking.

### 2.105 F-013 _run_with_timeout (cleanup_staged)
unreachable share لا يُجَمِّد UI.

### 2.106 winerror-first classification
programmatic + text fallback.

### 2.107 Atomic write patterns reusable
across 5 services (excel_exporter، ical_exporter، file_manager، upload_staging، import_writer).

### 2.108 SMB retry pattern reusable
3-attempt × exponential backoff شائع.

### 2.109 Tripwires + KNOWN LIMITATIONs documented
~10 explicit tripwire comments.

### 2.110 Tests pinned للـ critical invariants
F-011، F-018، F-31، CR-01، F-38، Batch 10، CB-01.

## 3. ملخّص نقاط القوة

110+ سلوك load-bearing. الأنماط الأقوى:

- **Atomicity discipline**: CR-01 (import)، F-21 (case_service)، Patch 1 #20 (purge)، Phase 4 (staging)، CLI-12/BUG-07/FM-02 (copy).
- **Race protection**: F-001 (notifier sentinel)、F-018 (tombstone)、F-031 (lock snapshot)、F-009 (staging timeout)、F-028 (5-min age guard)、CB-01 (breaker invariant).
- **Failure recovery**: F-38 (backup fallback)、CLI-14/CAS-01 (compensating delete)、Issue 016 (SMB retry)、F-37 (formula scrubbing)、F-014 (reconciliation).
- **Scope awareness**: F-005、F-006、F-008.
- **Generation guards**: F-017、IMP-02、FB-002.
- **Time conventions**: Issue 012、CLI-08、CLI-15、Batch 07 / Snake.md 6.18 dual-clock.
- **Defensive parsing**: F-37、CLI-10、F-09/CLI-09、Batch 08 / Snake.md 7.7 byte-fold.
- **Sanitization**: Batch 08 / Snake.md 7.1+7.2+7.3+7.24、ASC-01.
- **Bounded resources**: F-14、Batch 08 / Snake.md 7.21، CR-03.
- **Defense-in-depth**: NTF-02 + CLI-13、F-007、F-033.
- **Auth resilience**: Batch 10.
- **Suspend/resume**: Batch 07 / Snake.md 6.8、CLI-05.
- **Tripwires + KNOWN LIMITATIONs documented**: ~10 explicit.
- **Tests pinned للـ critical invariants**.
- **Role models** (clean files): circuit_breaker، excel_importer، import_validator، ical_exporter، case_service (no globals)، file_manager (no DB).

الـ "stack" يَكشف عن **production-hardened services & jobs** — كل safety measure له marker تاريخي يَشرحه.
