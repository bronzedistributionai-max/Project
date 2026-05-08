# 17 — Known Issues — Fixed (Services & Jobs Historical)

## 1. الغرض

bugs تاريخية تم إصلاحها في Services & Jobs، موثقة بـ markers.

## 2. الـ Marker Taxonomy

| Prefix | المعنى |
|--------|--------|
| `F-NN` / `F-NNN` | Fix marker |
| `CR-N` / `CR-NN` | Code review |
| `CLI-NN` | Client-related |
| `IMP-NN` | Import pipeline |
| `IW-NN` | Import writer |
| `FM-NN` | File manager |
| `EXP-NN` | Export |
| `ICAL-NN` | iCal exporter |
| `CAS-NN` | Case service |
| `NTF-NN` | Notifier |
| `UPLD-NN` | Upload staging |
| `CB-NN` | Circuit breaker |
| `Batch NN / Snake.md X.Y` | Batched cleanup |
| `error.md #N` | External error log |
| `Issue 0NN` | Issue tracker |
| `Patch 1 #N` | Patch series |
| `analysis/00N` | Analysis docs |
| `H-N` | Hardening |
| `G-N` | General fix |
| `LO-N` | Logger / observability |
| `BUG-NN` | Bug-numbered |
| `R-N-N` | Roadmap requirement |
| `Phase N` | Multi-phase work |
| `ASC-NN` | ASCII / sanitize |
| `FB-NNN` | File-backed cache |

## 3. أهم الـ Fixes الموَثَّقة

### Scheduler

#### F-002 — listener reschedule budget alignment
**المشكلة**: misfire_grace_time stale بعد interval change.
**الحل**: align grace + minimum 300s (F-019).

#### F-003 — backup connection close
**المشكلة**: `with` form لا يُغْلِق connection.
**الحل**: explicit try/finally close.

#### F-004 — history cleanup background
**المشكلة**: history cleanup في main thread froze UI.
**الحل**: moved to background scheduler job.

#### F-009 — write-lock timeout
**المشكلة**: TOCTOU في check→decide.
**الحل**: timeout-based acquire.

#### F-014 — F-014 reconciliation
**المشكلة**: orphan folders post-purge silent.
**الحل**: reconciliation phase + AUDIT_LOG_FAILURE.

#### F-015 — backup connection 120s timeout
**المشكلة**: 5s timeout على backup connection فشل في slow shares.
**الحل**: 120s timeout.

#### F-019 — minimum 300s misfire grace
**المشكلة**: slow cycles على large DBs triggered spurious EVENT_JOB_MISSED.
**الحل**: minimum 300s.

#### F-031 — lock snapshot pattern
**المشكلة**: init() rebound _run_cycle_lock، old cycle's release acted على different instance.
**الحل**: snapshot lock locally before acquire.

#### F-031b — refuse re-init while running
**المشكلة**: concurrent re-init re-bound globals underneath active worker.
**الحل**: refuse re-init while previous scheduler still running.

#### CLI-05 — DATE job for catch-up
**المشكلة**: inline catch-up ran on health-check thread، competed for executor slot.
**الحل**: schedule one-shot DATE job.

#### CLI-15 — explicit localzone
**المشكلة**: APScheduler default pinned TZ at construction.
**الحل**: pass localzone to CronTrigger.

#### CLI-18 — replace lock on init
**المشكلة**: lingering hold from previous lifecycle starved new scheduler.
**الحل**: replace module-level lock on every init().

#### Batch 10 — AuthenticationError bypass breaker
**المشكلة**: revoked token tripped circuit breaker → manual recovery required.
**الحل**: AuthenticationError لا تُحْسَب كـ failure.

#### Patch 1 #20 — atomic purge
**المشكلة**: undelete during purge revived row pointing to deleted folder.
**الحل**: hold write_lock across DB purge AND folder delete.

#### Issue 012 — UTC backup filenames
**المشكلة**: DST fall-back duplicate filenames.
**الحل**: UTC stamp.

#### error.md #28 — disk usage probe
**المشكلة**: silent disk fill.
**الحل**: 20% WARN / 5% CRITICAL + DB_HEALTH_DEGRADED.

#### Batch 03 / Snake.md 6.3 — midnight reset cron
**المشكلة**: midnight reset coupling مع check_cycle.
**الحل**: separate cron at 00:05 local + MIDNIGHT_RESET_REQUESTED event.

#### Batch 07 / Snake.md 6.7 — Sentry forwarding
**المشكلة**: APScheduler local except swallowed traceback.
**الحل**: capture_exception explicitly.

#### Batch 07 / Snake.md 6.8 — suspend detection
**المشكلة**: laptop wake / VM resume undetected.
**الحل**: monotonic gap > 7260s → catch-up.

#### Batch 07 / Snake.md 6.9 — non-blocking lock
**المشكلة**: concurrent interval + startup-one-shot caused double-cycle.
**الحل**: non-blocking lock + max_instances=1.

#### Batch 07 / Snake.md 6.10 — NOTIFY_STARTUP per-day dedup
**المشكلة**: restart-storm produced multiple NOTIFY_STARTUP.
**الحل**: per-calendar-day dedup latch.

#### Batch 07 / Snake.md 6.14 — write_lock holds across folder deletion
**المشكلة**: concurrent undelete during folder delete.
**الحل**: hold write_lock across both.

#### Batch 07 / Snake.md 6.17 — reschedule decay
**المشكلة**: 5 misses في year → kill switch.
**الحل**: decay 1/hour.

#### R3-5 — backup write_lock contract
**المشكلة**: backup attempted to acquire write_lock.
**الحل**: WAL Connection.backup() doesn't need write_lock. tripwire documented.

#### R4-7 — daily staging cleanup
**المشكلة**: long-uptime instances accumulated stale staging dirs.
**الحل**: daily 24h scheduler job.

#### R4-14 — secondary backup
**المشكلة**: single backup location = SPOF.
**الحل**: configurable secondary path.

#### R5-4 — change_log heartbeat
**المشكلة**: long-idle servers left clients in timeout limbo.
**الحل**: 5-min heartbeat advances cursor.

#### R7-2 — backup_retention_count
**المشكلة**: retention hardcoded.
**الحل**: configurable from app_config.

#### H-3 — atomic snapshot_and_try_reset
**المشكلة**: TOCTOU between was_open + try_reset.
**الحل**: single lock acquisition (atomic).

#### analysis/004 — backward time clamp
**المشكلة**: paused VM / non-invariant TSC produced negative elapsed.
**الحل**: max(0, ...) clamp.

### Notifier

#### F-001 — sentinel pattern
**المشكلة**: TOCTOU على _active_window.
**الحل**: sentinel pattern.

#### F-006 — per-row column resolution
**المشكلة**: cross-workspace cases lost column mapping.
**الحل**: resolve column names PER ROW from case's scope.

#### F-007 — destroyed-widget guard
**المشكلة**: late click على dialog مَحذوف crashed.
**الحل**: try `_is_window_alive(window)` before mutation.

#### F-008 — column meta fallback
**المشكلة**: column meta failure crashed notifier.
**الحل**: hardcoded fallback.

#### F-033 — setWindowFlags re-entrancy guard
**المشكلة**: 5s topmost relax could delete widget mid-call.
**الحل**: wrap في RuntimeError guard.

#### G-7 — main-thread invariant enforced
**المشكلة**: off-thread show() = undefined Qt.
**الحل**: QThread check + RuntimeError.

#### LO-7 — view_details guard
**المشكلة**: missing callback → silent skip.
**الحل**: log + skip.

#### CLI-13 — sentinel rollback
**المشكلة**: failed show() left _active_window في sentinel.
**الحل**: rollback في exception handler.

#### NTF-02 — finished.connect ordering
**المشكلة**: finished.connect failure بعد _active_window assignment → window عالق.
**الحل**: connect BEFORE assignment.

#### R3-6 — per-PC opt-out
**المشكلة**: notifications على every PC في multi-client setup.
**الحل**: notifications_enabled_on_this_pc flag.

#### F-03 — threading lock for active_window
**المشكلة**: TOCTOU.
**الحل**: threading.Lock.

### Case Service

#### CR-2 / CR-3 / HI-5 — façade existence
**المشكلة**: multi-step Save scattered في UI.
**الحل**: case_service façade.

#### CR-3 — file-spec chain version threading
**المشكلة**: stale version على retries.
**الحل**: thread version forward.

#### F-008 — column meta diagnostic fallback
**المشكلة**: hardcoded column names في error logs.
**الحل**: dynamic per-scope.

#### F-21 — batched file column writes
**المشكلة**: per-spec update_case → OCC contention.
**الحل**: ONE update_case for all specs.

#### F-22 — real version read
**المشكلة**: hardcoded version=1 على first update.
**الحل**: read real version من inserted row.

#### CLI-07 — auto-clear deadline
**المشكلة**: case marked is_na=True بدون مَسْح deadline.
**الحل**: auto-clear in case_service.

#### CLI-14 — compensating delete
**المشكلة**: file copy succeeded + DB update failed → orphan files.
**الحل**: compensating delete.

#### CAS-01 — surface undeleted orphans
**المشكلة**: failed delete attempts silent.
**الحل**: warnings list (max 5 + "…").

### Import Validator

#### F-005 — scope-aware
**المشكلة**: cross-workspace import مَكسور.
**الحل**: essential roles + duplicate keys + metadata read from TARGET workspace.

#### F-017 — atomic snapshot
**المشكلة**: race window between mapping read + generation read.
**الحل**: capture (mapping، generation) under ONE lock.

#### F-21 — _row_num pre-stamp
**المشكلة**: row numbers shifted على re-validation of filtered subsets.
**الحل**: pre-stamp _row_num.

#### F-30 — origin namespace
**المشكلة**: per-row sentinels collided between existing case_id + incoming row_num.
**الحل**: 'existing' vs 'incoming' tagging.

#### G-4 — tuple shape consistency
**المشكلة**: _make_key sentinel didn't match normal key shape.
**الحل**: unified tuple shape.

#### CLI-21 — placeholder surface
**المشكلة**: 'TBD'، 'pending'، 'N/A' silently treated as empty.
**الحل**: warnings surface.

### Import Writer

#### CR-01 — single transaction
**المشكلة**: per-batch transaction = partial state على failure.
**الحل**: entire import single BEGIN IMMEDIATE…COMMIT.

#### F-005 — scope-aware writes
**المشكلة**: writes always to active workspace.
**الحل**: scope plumbed through.

#### F-013 — frozen column order
**المشكلة**: dict iteration drift between INSERT builds.
**الحل**: list(values.keys()) frozen.

#### F-015 — control char rejection
**المشكلة**: NULL bytes silently truncated by SQLite drivers.
**الحل**: reject control chars في status names.

#### F-017 / IMP-02 — generation check
**المشكلة**: writer used stale metadata.
**الحل**: verify generation == report.cache_generation.

#### F-018 — tombstone race
**المشكلة**: UPDATE could revive soft-deleted row.
**الحل**: AND deleted_at IS NULL.

#### F-020 — fixable items guard
**المشكلة**: silent date parse failures.
**الحل**: refuse import + surface dropped status names.

#### F-37 — formula scrubbing
**المشكلة**: unevaluated formulas في DB.
**الحل**: scrub + log + optional surface.

#### F-38 — two-layer backup
**المشكلة**: primary backup failure = no recovery.
**الحل**: primary + %TEMP% fallback. BackupRequiredError لو both fail.

#### ME-4 — re-SELECT after INSERT OR IGNORE
**المشكلة**: lastrowid version-dependent semantics.
**الحل**: re-SELECT.

#### H-6 — deferred column_meta
**المشكلة**: stale meta على failed/cancelled import.
**الحل**: apply AFTER commit.

#### IW-01 — apply deferred meta على zero-row commit
**المشكلة**: cancel + zero rows → meta changes lost.
**الحل**: apply deferred even على zero-row.

#### IMP-01 — log formula body truncated
**المشكلة**: "X cells dropped" مع لا context.
**الحل**: log formula body (80 chars).

### Excel Importer

#### F-09 / CLI-09 — file handle release
**المشكلة**: openpyxl held OS handle على exception → "file locked".
**الحل**: open with 'rb' context.

#### F-37 — formula scrubbing
**المشكلة**: unevaluated formulas reached _clean_value.
**الحل**: scrub to None + log.

#### CLI-10 — xlsx-bomb defense
**المشكلة**: 20:1 compression ratio caused OOM.
**الحل**: lightweight row-count probe BEFORE pd.read_excel.

### Excel Exporter

#### F-014 — leading whitespace strip
**المشكلة**: Excel ignores leading whitespace في formula check.
**الحل**: strip BEFORE check.

#### F-015 — column meta source
**المشكلة**: hardcoded column list.
**الحل**: build from column_meta_db.

#### ASC-01 — widen invisible-prefix stripset
**المشكلة**: invisible Unicode prefixes bypassed formula check.
**الحل**: catch every control-adjacent hider.

#### CLI-11 — vectorized column widths
**المشكلة**: O(N*M) double loop.
**الحل**: pandas .apply() (O(N+M)).

#### EXP-01 — sort by display_order
**المشكلة**: legacy hardcoded order ignored user customization.
**الحل**: sort by display_order/sort_order.

#### Batch 08 / Snake.md 7.24 — invisible-prefix normalization
**المشكلة**: BOM، zero-width، directional formatting bypassed defense.
**الحل**: map invisible prefixes to None قبل check.

### iCal Exporter

#### CLI-08 — local-today comparison
**المشكلة**: UTC comparison off-by-one في timezone extremes.
**الحل**: compare against LOCAL today.

#### CLI-20 — pathological fold fallback
**المشكلة**: codepoint > 75 bytes crashed.
**الحل**: errors='replace'.

#### ICAL-01 — stable UID + content hash
**المشكلة**: re-insert reused auto-increment ID after restore → UID collision.
**الحل**: scope + content hash.

#### Batch 08 / Snake.md 7.6 — atomic write retry
**المشكلة**: Outlook holding .ics open caused PermissionError.
**الحل**: 3-attempt retry.

#### Batch 08 / Snake.md 7.7 — UTF-8 byte fold
**المشكلة**: char-count fold caused mojibake في Arabic / CJK.
**الحل**: byte-length fold + UTF-8 boundary.

#### Batch 08 / Snake.md 7.8 — content hash UID
documented في ICAL-01.

### File Manager

#### F-14 — file count limit
**المشكلة**: unbounded files per case.
**الحل**: 50-file limit + skip remaining.

#### F-028 — 5-min age guard
**المشكلة**: cleanup_orphaned_folders raced concurrent insert.
**الحل**: skip folders < 5 min old.

#### FM-01 — folder cache
**المشكلة**: SMB mkdir round-trips.
**الحل**: cache + lock.

#### FM-02 — retry os.replace
**المشكلة**: Explorer / AV transient locks.
**الحل**: 3-attempt retry exponential backoff.

#### FB-002 — cache invalidation على delete
**المشكلة**: stale cache after case_id reuse (rare).
**الحل**: invalidate على successful delete.

#### CLI-12 — atomic logo copy
**المشكلة**: mid-copy failure truncated existing logo.
**الحل**: tmp + replace.

#### BUG-07 — atomic attachment copy
**المشكلة**: same as CLI-12 but للـ attachments.
**الحل**: tmp + replace.

#### BUG-08 — path containment via _is_under
**المشكلة**: startswith allowed sibling `C:\staging_backup` claimed inside `C:\staging`.
**الحل**: directory boundary check.

#### Issue 011 — case-insensitive cache key
**المشكلة**: Windows case-insensitive FS, Python case-sensitive dict key.
**الحل**: os.path.normcase.

#### Issue 016 — SMB retry
**المشكلة**: Windows oplock window (~100-300ms).
**الحل**: 3-attempt × 0.2/0.4/0.8s.

#### Batch 08 / Snake.md 7.1+7.2 — sanitize_user_filename
**المشكلة**: Windows reserved names، traversal، NUL bytes، NTFS ADS.
**الحل**: strict sanitization.

#### Batch 08 / Snake.md 7.11 — verify folder gone after rmtree
**المشكلة**: oplock can leave dir on disk despite rmtree.
**الحل**: verify exists() = False.

#### Batch 08 / Snake.md 7.21 — bounded probe + uuid
**المشكلة**: 999-step probe على heavy duplicate names.
**الحل**: foo_1..foo_5 then uuid.

#### Batch 08 / Snake.md 7.22 — prefer ctime over mtime
**المشكلة**: mtime bumped على every file change in folder.
**الحل**: ctime (creation time، immutable on Windows).

### Upload Staging

(Most documented في Communication/current/14_known_issues_fixed.md. Same fixes apply here)

- F-009 wall-clock + grace + flag detection.
- F-010 bounded recovery probe.
- F-011 heartbeat-protected lock marker.
- F-013 cleanup_staged timeout.
- UPLD-01 configurable promote timeout.
- UPLD-02 (Step 1+2+3+follow-up) — pending orphans + grace + retry + age-gate.
- Phase 4 atomic quarantine.
- Phase 5A.2 timing observability.
- Batch 08 / Snake.md 7.1+7.3+7.4 sanitization + path containment.
- BUG-08 _is_under directory boundary.
- 2026-04-23 stat-based existence + share-probe-classify.
- F-014 follow-up no dedup on AUDIT_LOG_FAILURE (KNOWN LIMITATION, see 16).

### Circuit Breaker

- CB-01 invariant.
- Batch 07 / Snake.md 6.18 dual-clock.
- analysis/004 backward time clamp.
- F-31b distinct reset() from record_success.
- H-3 atomic snapshot_and_try_reset.

## 4. ملخّص

80+ marker موَثَّق في Services & Jobs. الأنماط الأهم:

- **Atomicity**: CR-01 (import)، F-21 (case_service batched)، Patch 1 #20 (atomic purge)، Phase 4 (staging quarantine)، CLI-12/BUG-07/FM-02 (atomic copy).
- **Race protection**: F-001 (notifier sentinel)، F-018 (tombstone)، F-031 (lock snapshot)، F-009 (staging timeout)، F-028 (5-min age guard)، CB-01 (breaker invariant).
- **Failure recovery**: F-38 (backup fallback)، CLI-14/CAS-01 (compensating delete)، Issue 016 (SMB retry)، F-37 (formula scrubbing)، F-014 (reconciliation).
- **Scope awareness**: F-005 (import + case_service)، F-006 (notifier per-row)، F-008 (column fallback).
- **Generation guards**: F-017 (validator)، IMP-02 (writer)، FB-002 (folder cache invalidation).
- **Time conventions**: Issue 012 (UTC backup)، CLI-08 (iCal local-today)، CLI-15 (explicit localzone)، Batch 07 / Snake.md 6.18 (dual-clock).
- **Defensive parsing**: F-37 / CLI-10 / F-09 / CLI-09 (excel)، Batch 08 / Snake.md 7.7 (RFC 5545 byte-fold).
- **Sanitization**: Batch 08 / Snake.md 7.1+7.2+7.3 (filenames)، Batch 08 / Snake.md 7.24 + ASC-01 (formula injection).
- **Bounded resources**: F-14 (file count)، Batch 08 / Snake.md 7.21 (probe bound)، CR-03 (notification queue، BL-side).
- **Defense-in-depth**: NTF-02 + CLI-13 (sentinel rollback)، F-007 (destroyed widget)، F-033 (setWindowFlags).
- **Auth resilience**: Batch 10 (AuthenticationError bypass).
- **Suspend/resume**: Batch 07 / Snake.md 6.8 (suspend detect)، CLI-05 (catch-up DATE).

## 5. ملاحظات للمستقبل

كل bug تاريخي = invariant خفي يَنتقل سلوكياً. الـ implementations تُحَسَّم في `future/`. لكن:
- "atomic import = single transaction" يَنتقل (CR-01).
- "compensating delete + surface failures" يَنتقل (CLI-14 / CAS-01).
- "scope-aware pipeline" يَنتقل (F-005).
- "generation guard between validate + write" يَنتقل (F-017 / IMP-02).
- "atomic file staging + heartbeat" يَنتقل (Phase 4 + F-011).
- "circuit breaker dual-clock" يَنتقل (CB-01 + Batch 07 / Snake.md 6.18).
- "F-31 lock snapshot" يَنتقل.
- "AuthenticationError bypass breaker" يَنتقل (Batch 10).
- "atomic quarantine purge" يَنتقل (Patch 1 #20).
- "RFC 5545 byte-fold" يَنتقل (Batch 08 / Snake.md 7.7).
- "stable iCal UID" يَنتقل (ICAL-01).
- "filename sanitization" يَنتقل (Batch 08 / Snake.md 7.1+7.2+7.3).
- "formula injection defense" يَنتقل (Batch 08 / Snake.md 7.24 + ASC-01).
- "memory budget + xlsx-bomb defense" يَنتقل (CLI-10).
- "5-min age guard" يَنتقل (F-028).
- "SMB retry pattern" يَنتقل (Issue 016 + UPLD-02).
- "main-thread QDialog" يَنتقل (G-7).
- "singleton notification" يَنتقل (F-001 + sentinel).
