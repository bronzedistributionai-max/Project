# 16 — Known Issues — Active (Services & Jobs)

## 1. الغرض

مشاكل حالية مَعروفة في Services & Jobs. لم تُحلّ بعد. توصيف فقط.

## 2. KNOWN LIMITATIONs / TRIPWIREs / TODOs

### 2.1 F-011 heartbeat = mitigation NOT invariant (upload_staging)
**KNOWN LIMITATION** (lines 1701-1707):
- Heartbeat-protected lock marker = cleanup-race MITIGATION.
- لو heartbeat fails، worst-case = pre-fix behavior (1h reaping risk).
**INVARIANT** (documented): any future bypass (alternative streaming uploader، direct shutil.copy script) MUST inherit heartbeat.
**Tripwire**: invariant غير enforceable بـ static analysis.

### 2.2 F-37b cached formula values accepted silently (excel_importer)
**KNOWN LIMITATION** (lines 195-222):
- formula `="=TODAY()"` saved as cached value `2026-04-26` accepted as legitimate data.
- semantic corruption risk لو values are stale or error references.
- Deferred fix requires dual-mode openpyxl open + UI documentation.

### 2.3 AUDIT_LOG_FAILURE no dedup (scheduler purge_deletions + upload_staging)
**KNOWN LIMITATION** (scheduler.py:689-709):
- Stuck orphan folders → AUDIT_LOG_FAILURE re-emits daily.
- Reason: transient OS grip expected; permanent dedup re-opens failure-tracking-table question.
**TRIPWIRE**: لو 7+ consecutive daily cycles same folder → add persistent attempt counter or surface في settings UI.

### 2.4 IMPORT_COMPLETED published by caller (import_writer)
**KNOWN LIMITATION** (lines 1209-1212):
- Events.IMPORT_COMPLETED NOT published هنا (QThread event loop not active).
- Caller (`_ImportWriteWorker._on_done` على main thread) responsible.
- cross-layer hidden contract.

### 2.5 Atomic snapshot fallback availability (import_validator)
**KNOWN TRADE-OFF** (lines 557-573):
- atomic snapshot fallback chooses AVAILABILITY over fail-fast.
- لو exception على capture → continue with legacy per-role lookup (no snapshot، no writer guard).
**TRIPWIRE**: لو metadata churn causes data loss → flip availability branch to raise.

### 2.6 date_fields excluded from atomic snapshot (import_validator)
**TRIPWIRE** (lines 533-535، 570-573):
- date_fields consumed during validate ONLY. لا stored or checked by writer.
- لو imports report "wrong date format in changed column" → extend atomic snapshot.

### 2.7 Non-English Windows credential detection (upload_staging)
**KNOWN LIMITATION** (lines 436-452):
- text-matching fallback covers English error strings only.
- non-English Windows (Arabic، Chinese، Spanish) → classification = UNKNOWN.
**TRIPWIRE**: لو reports of UNKNOWN failures from non-English locales → add localized strings or check `winerror` first.

### 2.8 Programming errors absorbed in QThread (upload_staging)
**KNOWN LIMITATION** (lines 318-342):
- TypeError, ValueError, AttributeError absorbed → UNKNOWN.
- Reason: prevent QThread.run() hang.
**TRIPWIRE**: لو _TestWorker.run() audited to add try/except، can re-raise programming errors.

### 2.9 BaseWindow inheritance forbidden (notifier)
**Tripwire** (lines 5-29):
- "DO NOT change this" — BaseWindow inheritance يَهْدِم multi-notification flow.
- subscriptions must be wired manually.

### 2.10 case_id never reused assumption (file_manager)
**KNOWN ASSUMPTION** (FB-002 comment):
- AUTOINCREMENT never reuses في normal operation.
- future schema change قد يَنتهك.

### 2.11 TOCTOU symlink check (file_manager)
**Accepted limitation** (lines 387، 473):
- single-user desktop app accepts.
- unsafe على network storage.

### 2.12 Folder-size O(N) walk (file_manager)
**KNOWN** (lines 633-642):
- rglob walk، لا cache.

### 2.13 Tier 3 backup deferred (import_writer F-38)
**Deferred**:
- "CONFIRM NO BACKUP" dialog requires cross-thread Qt marshalling.
- exceeds audit PR-size limit.

### 2.14 Stale keep-alive heuristic (api_client KNOWN LIMITATION)
- mentioned cross-layer (Communication owns).
- not a Services & Jobs issue per se.

### 2.15 5 MB /changes payload cap (cross-layer)
- Communication-owned.

### 2.16 No dedup on AUDIT_LOG_FAILURE
- already في 2.3 above.

### 2.17 Initial tmp write not retried (excel_exporter)
**KNOWN** (lines 159-171):
- Retry only during final os.replace.
- initial tmp write not retried.

### 2.18 Multi-server HA NOT supported
- Single PID lock = single-process design.
- 2 schedulers → double notifications. NOT supported.

### 2.19 Schedule-driven cycle (NO event-driven)
- check_cycle = interval-based.
- mid-day case insertion → wait until next cycle.

### 2.20 Single notification queue
- لو UI thread stalled → queue grows.
- CR-03 bounded but loses notifications.

### 2.21 Cycle lock contention
- 1 cycle at a time.
- لو cycle takes 10 seconds → midnight reset delayed.

### 2.22 No event sourcing
- State mutation via direct UPDATE.
- لا audit trail of "case-was-classified-X-on-day-Y".

### 2.23 Hardcoded thresholds (15+)
**KNOWN**:
- 5 failures / 300s breaker.
- 7260s suspend detect.
- 20%/5% disk warn/critical.
- 30 days soft-delete retention.
- 50 files per case، 50 MB file size، 100 MB folder size.
- 240 chars path length.
- 5 sequential probes + uuid.
- 300s orphan age guard.
- 75 octets RFC 5545 line fold.
- -P1D VALARM trigger.
- 500 MB import memory budget.
- 1000 default batch size، 200,000 max rows.
- 500ms promotion grace، 60s heartbeat، 100 pending orphans cap، 45s drain min age.

### 2.24 R3-5 backup write_lock prohibition = comment-only
**KNOWN**:
- Tripwire: backup MUST NOT acquire write_lock.
- Enforcement = comment.
- لا compile-time guard.

### 2.25 R5-4 heartbeat scheduler→rpc_app coupling
**KNOWN**: cross-layer hidden contract. documented في scheduler docstring.

### 2.26 Initial proxy install timing assumption (excel_exporter)
**KNOWN LIMITATION** (lines 283-288):
- assumes cases_db + column_meta_db proxy installed قبل export invoked.
- delayed async proxy install would break client-mode export.

### 2.27 Hidden cross-layer contracts in comments only
**KNOWN**:
- F-12 main-thread atomic_reset_notified.
- R3-5 backup write_lock prohibition.
- R5-4 heartbeat dependency.
- F-31 lock snapshot pattern.
- F-014 reconciliation phase ordering.
- Patch 1 #20 atomic purge ordering.
- F-017 generation guard contract between validator + writer.
- IW-01 deferred meta على zero-row commit.

documented في code comments. typo doesn't fail at runtime.

### 2.28 No automated tests for full failure-injection
**KNOWN**:
- Pinned tests cover key fixes (F-011، F-018، F-31، CR-01، F-38، Batch 10).
- Full failure-injection coverage gap.

### 2.29 No metrics on Services & Jobs health
**KNOWN**:
- No p95/p99 latency tracking per service.
- No error rate buckets per service.

### 2.30 Status name dropped silently if invalid (import_writer F-15)
**Behavior**: log WARNING + drop + mark `_dropped_status_name`.
**KNOWN**: user might miss the warning. status simply not created.

## 3. مشاكل بنيوية

### 3.1 الحجم
- `scheduler.py`: 1,405 سطر.
- `import_writer.py`: 1,214 سطر.
- `import_validator.py`: 853 سطر.
- `upload_staging.py`: 2,095 سطر.
- 4 files > 700 سطر، 3 > 1000.

### 3.2 No clear "service" abstraction
- 9 services (scheduler، notifier، case_service، import_validator، import_writer، excel_importer، excel_exporter، ical_exporter، file_manager).
- + upload_staging (shared)، circuit_breaker (touched).
- لا common interface / lifecycle.

### 3.3 Module-level globals across files
- scheduler: ~20.
- upload_staging: ~10.
- file_manager: 2.
- notifier: 4.
- circuit_breaker: 0 (clean).

### 3.4 Hidden cross-layer contracts
documented في 2.27 above.

### 3.5 Multiple ad-hoc retry/backoff implementations
- 6 separate retry implementations (scheduler، file_manager، upload_staging، excel_exporter، ical_exporter، import_writer).

### 3.6 Multiple lock instances
- ~15 locks across Services.
- cross-file lock-ordering analysis required.

### 3.7 Hardcoded thresholds (15+)
documented في 2.23 above.

### 3.8 Scheduler-tray UI direct call
- boundary violation.

### 3.9 Scheduler-rpc_app heartbeat coupling
- boundary violation.

### 3.10 Notifier-PyQt6 coupling
- boundary violation.

### 3.11 import_writer Engine direct (database.get_connection)
- bypasses Repository layer.

## 4. Tripwires موَثَّقة (من الكود)

- "DO NOT bypass _append_change" (rpc_app — change_log).
- "DO NOT acquire write_lock in backup" (scheduler R3-5).
- "DO NOT change BaseWindow inheritance" (notifier).
- "INVARIANT: any future bypass of upload_staging MUST implement heartbeat" (F-011).
- "DO NOT remove _assert_invariant_locked" (circuit_breaker CB-01).
- "lock-ordering analysis required" (cross-file).

## 5. Gaps في التوثيق

- circuit_breaker dual-clock interaction with scheduler suspend-detect = coverage gap.
- Multi-server HA pathway (NOT supported).
- IPv6 / cross-platform support gaps.
- Cross-platform server_setup (Windows-only via Communication).
- F-25 invite deprecation (Communication، not Services).
- F-37b cached formula deferred fix.

## 6. الخلاصة

30 KNOWN LIMITATION + tripwire + active issue + 11 مشاكل بنيوية + 6 tripwires.
معظم الـ active issues = config rigidity، missing observability، أو acceptable trade-offs.
الـ structural issues = monolithic + cross-layer coupling — تُعالَج في `future/`.
