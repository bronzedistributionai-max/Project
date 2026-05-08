# 13 — Known Issues (Fixed) — Historical Markers

## 1. الغرض

تَوصيف القضايا التي حُلِّت في current، مع markers تاريخيَّة موجودة في الكود (verified by reading the actual code + comments).

## 2. F-002 / F-003 unification — fail-loud setup_logging (2026-04-22)

### 2.1 Pre-fix problem
**Source**: utils/logger.py:65-102 (docstring documenting pre-fix).

**Quote**:
> "Pre-fix, ``setup_logging`` had two inconsistent failure modes for the same class of underlying problem:
>   1. ``LOGS_DIR.mkdir`` UNWRAPPED — any OSError propagated out of ``main()`` uncaught. In ``console=False`` frozen builds, the interpreter's default 'print traceback to stderr' vanished into a null stderr and the user saw the process silently die.
>   2. File handler creation WRAPPED in ``try/except`` that printed to stderr and continued. In ``console=False`` frozen builds, stderr is ``None`` so the print did nothing AND root_logger ended up with zero handlers — the app ran completely blind."

### 2.2 Fix
- LOGS_DIR creation failure → `LoggingSetupError(kind='logs_dir')` (lines 283-294).
- All handler attachment failed AND stderr unavailable → `LoggingSetupError(kind='no_handlers')` (lines 379-387).
- File handler failure WITH stderr available → degraded but observable (console fallback).
- main.py catches → MessageBoxW + sys.exit(1) (main.py:2367-2400).

### 2.3 Tests pinning
- `test_setup_logging_raises_on_logs_dir_creation_failure` (test_logger_rpc_handler.py:78-108).
- `test_setup_logging_raises_when_no_handler_can_be_attached` (test_logger_rpc_handler.py:111-157).
- `test_setup_logging_keeps_app_alive_when_stderr_is_available` (test_logger_rpc_handler.py:160-210).
- `test_logging_setup_error_is_runtime_not_os_error` (test_logger_rpc_handler.py:213-223).

## 3. F-008 — Sentry per-install salt (audit fix)

### 3.1 Pre-fix problem
**Source**: utils/sentry_setup.py:158-183 (docstring).

**Quote**:
> "Pre-fix this function defaulted to the public literal ``'trademarkmonitor-v1'`` whenever ``TRADEM_SENTRY_SALT`` was unset. Because no audited code provisioned that env var, every install used the same salt and every user.id was a deterministic, dictionary-recoverable digest of the local username — anyone with Sentry access could correlate the same user across deployments OR recompute the digest for candidate usernames offline."

### 3.2 Fix
- Resolution order: env var → local_settings.json → None (sentry_setup.py:158-226).
- 256-bit `secrets.token_hex(32)` (line 203).
- `_hash_user` returns None لو salt unavailable (line 239).
- caller skips `set_user` (lines 311-318).

### 3.3 Tests pinning
- `test_F008_no_public_literal_salt_path_remains` (AST guard، test_F008_sentry_salt_per_install.py:47-90).
- `test_F008_resolve_user_salt_uses_env_var_when_present` (lines 93-96).
- `test_F008_resolve_user_salt_rejects_short_env_var` (lines 99-108).
- `test_F008_resolve_user_salt_generates_persistent_per_install_value` (lines 111-126).
- `test_F008_per_install_salts_differ_across_machines` (lines 129-143).
- `test_F008_hash_user_returns_none_when_no_salt_available` (lines 146-165).
- `test_F008_hash_user_returns_stable_digest_with_salt` (lines 168-176).

## 4. F-008 — Diagnostic redaction layer (2026-04-24)

### 4.1 Pre-fix problem
**Source**: tests/test_F008_diagnostic_redaction.py:2-13 (docstring).

**Quote**:
> "F-008: ``utils.diagnostic.fetch()`` + ``_redact_payload()`` exist specifically so that every absolute path in a diagnostic payload is replaced with a token (``{USERPROFILE}`` / ``{LOCALAPPDATA}`` / ``{BASE_DIR}``) before the user shares the report. The settings window's ``_on_diagnostic_report`` action BUILDS THE REPORT MANUALLY — string-joining ``BASE_DIR`` / ``DB_PATH`` / ``BACKUPS_DIR`` and appending the tail of ``app.log`` verbatim — then saves the file to disk and shows it in a dialog. The redaction layer never runs, so the saved report routinely contains the Windows username embedded in ``C:\Users\<name>\...`` paths."

### 4.2 Fix
- New public `utils.diagnostic.redact_text(text)` helper (utils/diagnostic.py:89-111).
- Reuses نَفس redaction map as `_redact_payload`.
- `ui.settings_window._on_diagnostic_report` calls `redact_text(report_text)` قَبل save/display (settings_window.py:921-922).

### 4.3 Tests pinning
- 9 tests في `test_F008_diagnostic_redaction.py`:
  - `test_redact_text_masks_localappdata`.
  - `test_redact_text_masks_userprofile`.
  - `test_redact_text_masks_base_dir`.
  - `test_redact_text_is_idempotent`.
  - `test_redact_text_case_insensitive`.
  - `test_redact_text_handles_multiline_log_tail`.
  - `test_redact_text_no_map_returns_input_unchanged`.
  - `test_redact_text_accepts_non_string_gracefully`.
  - `test_settings_window_diagnostic_report_invokes_redact_text` (AST guard).

## 5. MAIN-12 — Own logger sentinel (2026-04-17)

### 5.1 Pre-fix problem
**Source**: utils/logger.py:55-62 (docstring).

**Quote**:
> "MAIN-12 FIX (2026-04-17): our own idempotency flag so a third-party import that attached a root handler before setup_logging ran cannot cause us to skip installing app.log / rpc.log. Previously the guard was ``if root_logger.handlers: return`` — any transitively-imported library that called logging.basicConfig() first silently disabled our rotating file handlers, meaning 'send us your app.log' requests got nothing back."

### 5.2 Fix
- Module-level `_logger_initialized: bool = False` (line 62).
- Check at start of `_setup_logging_locked` (line 272).
- Latched at END (lines 391-394).

## 6. LOG-01 — Rollover cooldown reduction + emergency override (2026-04-17)

### 6.1 Pre-fix problem
**Source**: utils/logger.py:160-167 (comment).

**Quote**:
> "LOG-01 FIX (2026-04-17): reduced from 60s to 10s. The old value meant a brief AV scan (cleared in 2-3s) still suppressed rollover for nearly a minute — during which a chatty process could add hundreds of MB to the log file."

Plus emergency override (lines 169-174):
> "LOG-01 FIX (2026-04-17): when the file has grown WELL past ``maxBytes`` during the cooldown, an extra attempt is warranted even if the cooldown has not expired — disk exhaustion protection. We trigger an 'emergency' rollover attempt once the file is ``_EMERGENCY_ROLLOVER_MULTIPLIER``× its configured maxBytes."

### 6.2 Fix
- `_ROLLOVER_COOLDOWN_SECONDS = 10.0` (line 168).
- `_EMERGENCY_ROLLOVER_MULTIPLIER = 3` (line 174).
- `shouldRollover` checks file size during cooldown (lines 198-212).

## 7. Batch 08 / Snake.md 7.17 — Retry rotation handler

### 7.1 Pre-fix problem
**Source**: utils/logger.py:140-151 (docstring).

**Quote**:
> "Batch 08 / Snake.md 7.17: retry ``doRollover`` on Windows when another process (Notepad, AV on-access scan, Windows Search indexer) has the log file open. Standard ``RotatingFileHandler.doRollover`` calls ``os.rename`` which fails with ``PermissionError: [WinError 32]``. Python's logger then silently falls back to writing to the same file — rotation NEVER happens and the log grows past ``maxBytes``."

### 7.2 Fix
- `_RetryRotatingFileHandler` subclass (line 140).
- 5 retries × `_ROLLOVER_RETRY_DELAY * (attempt + 1)` (lines 217-228).

## 8. Batch 08 / Snake.md 7.18 — setup_logging serialization

### 8.1 Pre-fix problem
**Source**: utils/logger.py:46-52.

**Quote**:
> "The legacy 'if root_logger.handlers: return' check + subsequent ``addHandler`` calls are a race window. Two threads importing the logger concurrently (main + background worker during startup) could both pass the guard and each add a full handler set → every log line written twice, rotation triggered at half the intended size."

### 8.2 Fix
- `_setup_lock = _threading.Lock()` (line 53).
- `with _setup_lock:` يُحاط init (line 263).

## 9. R2-6 — RPC log channel separation

### 9.1 Pre-fix problem
**Source**: utils/logger.py:326-331 (comment).

**Quote**:
> "The 'rpc' logger is used by server/rpc_app.py and modules/api_client.py for request/response traces. It has a much larger rotation window because LAN traffic at 10 users can produce ~50 MB/day at INFO level."

### 9.2 Fix
- Separate `rpc.log` file (line 27).
- 50MB × 10 backups = ~550MB max disk window (lines 43-44).
- `propagate=False` (line 349).
- env override `RPC_LOG_LEVEL` (line 334).

## 10. R6-14 — threadName في format

### 10.1 Pre-fix problem
**Source**: utils/logger.py:36-39 (comment).

**Quote**:
> "R6-14: include thread name in the RPC log so concurrent worker traces can be untangled. Keep app.log format unchanged for tooling compatibility."

### 10.2 Fix
- `RPC_LOG_FORMAT` includes `%(threadName)-15s` (lines 37-39).
- `app.log` format unchanged.

## 11. F-008 — mkdir moved من module-level

### 11.1 Pre-fix problem
**Source**: utils/logger.py:29-31 (comment).

**Quote**:
> "F-008 fix: removed module-level mkdir to avoid side effects on import. Directory creation is now inside setup_logging(), consistent with the pattern in utils/helpers.py (ensure_dirs called from main at startup)."

### 11.2 Fix
- mkdir moved to `_setup_logging_locked` (lines 283-294).

## 12. Batch 05 / Snake.md 7.14 — Free-text scrubber + include_local_variables

### 12.1 Pre-fix problem
**Source**: utils/sentry_setup.py:39-47 (comment).

**Quote**:
> "Batch 05 / Snake.md 7.14: free-text scrubber for exception messages and log records. Sentry's structured fields only catch values keyed by ``_SENSITIVE_KEYS``; a string like ``'cannot save case for \\'Al-Rashid Holdings\\''`` bypasses every structured filter."

Plus include_local_variables (sentry_setup.py:270-277):
> "Batch 05 / Snake.md 7.14: ``include_local_variables=False`` stops the SDK from capturing stack-frame locals. Without this a crash inside e.g. ``import_writer._write_new_batch`` would ship every local dict (``row`` = full case fields including mark_text, owner_name) to Sentry — bypassing the ``_SENSITIVE_KEYS`` scrub which only sees top-level ``extra``."

### 12.2 Fix
- `_QUOTED_PAYLOAD_PATTERN` regex with 256-char bound (lines 50-52).
- `_scrub_free_text` function (lines 55-61).
- `include_local_variables=False` في `sentry_sdk.init` (line 291).
- Fallback لـ older SDK (lines 292-298).

## 13. Batch 05 / Snake.md 7.15 — Defensive scrubber wrapper

### 13.1 Pre-fix problem
**Source**: utils/sentry_setup.py:120-127 (docstring).

**Quote**:
> "Batch 05 / Snake.md 7.15: defensive wrapper around the real scrubber. If anything inside ``_scrub_event_core`` raises, Sentry SDK's documented behaviour is to DROP the event entirely — which means the very crash we wanted to capture is invisible. We swallow the bug, log it once, and return a minimal placeholder event so the report still reaches Sentry (with a tag noting the scrubber failed) instead of being lost."

### 13.2 Fix
- `_scrub_event` wrapper (lines 120-146).
- Returns minimal event مع `'scrubber_failed': 'true'` tag (lines 140-145).

## 14. MAIN-13 (Sentry context) — Threads frames scrub

### 14.1 Pre-fix problem
**Source**: utils/sentry_setup.py:94-98 (comment).

**Quote**:
> "MAIN-13 FIX (2026-04-17): scrub BOTH event['exception'] and event['threads'] stacktrace frames. The previous implementation only stripped locals from the exception branch — a legacy SDK version attaching a thread dump would have leaked frame locals (row dicts, mark_text etc.) past the scrubber."

### 14.2 Fix
- `_scrub_frames` closure scrubs both branches (lines 99-111).

## 15. Batch 05 / Snake.md 7.19 — Path redaction map

### 15.1 Pre-fix problem
**Source**: utils/diagnostic.py:11-16 (docstring).

**Quote**:
> "Batch 05 / Snake.md 7.19: every string in the returned payload is post-processed to replace the user's home directory, ``LOCALAPPDATA``, and the app's ``BASE_DIR`` with opaque tokens. Users routinely screenshot the diagnostic dialog and attach it to support tickets; the unredacted form leaks their Windows username (part of ``%USERPROFILE%``) in every absolute path."

### 15.2 Fix
- `_build_redaction_map` (lines 26-50).
- Sorted longest-first (line 49).
- Case-insensitive replace (lines 64-71).

## 16. R7-5 — Diagnostic transport selector

### 16.1 Pre-fix problem
**Source**: utils/diagnostic.py:3-10 (header docstring).

**Quote**:
> "R7-5: thin abstraction over /diagnostic that picks the right transport based on the current role.
>   - standalone / server : call rpc_app._build_diagnostic_payload() in-process
>   - client              : HTTP GET /diagnostic via the configured api_client
> Used by the settings dialog so the same display code works in both modes."

### 16.2 Fix
- `fetch()` function (lines 114-141).

## 17. F-044 / correct.md #11 — Atomic init_error read

### 17.1 Pre-fix problem
**Source**: rpc_app.py:1583 (comment).

**Quote**:
> "F-044 (correct.md #11): one atomic read so ``status`` and ``reason`` cannot disagree when a racing launcher clears the flag mid-request."

### 17.2 Fix
- `_init_error_lock` (line 58).
- `set_init_error` + `_get_init_error` يُحَيِّطون lock (lines 230-238).

## 18. SRV-04 — Metrics lock-pair snapshot (2026-04-17)

### 18.1 Pre-fix problem
**Source**: rpc_app.py:1457-1469 (comment).

**Quote**:
> "SRV-04 FIX (2026-04-17): read BOTH values under ``_persist_lock`` (the lock that wraps the full allocate → persist → append pipeline in ``record_change``). Previously this snapshot used only ``_changes_lock`` which is held for the seq-increment and the deque append separately — with a disk write between them outside the lock. A scraper reading between those two critical sections observed ``_change_seq`` advanced but ``_change_log`` not yet appended, producing seq > log_size and tripping monitoring alerts on a perfectly healthy server."

### 18.2 Fix
- `with _persist_lock: with _changes_lock: ...` (rpc_app.py:1470-1473).

## 19. F-001 — current_change_seq drops outer lock (audit follow-up to SRV-04)

### 19.1 Pre-fix problem
**Source**: rpc_app.py:2780-2796 (docstring).

**Quote**:
> "F-001 (audit fix, follow-up to SRV-04): returns ``_persisted_seq`` rather than the raw allocator ``_change_seq``. The two only diverge inside the narrow window record_change() / publish_change_after_commit() hold while a fresh entry has been allocated and persisted to disk but is not yet appended to the in-memory ``_change_log`` ring. Returning ``_change_seq`` here would let a client request the advanced cursor on its next /changes poll and receive a snapshot that excludes the matching entry — silent change loss."

### 19.2 Fix
- `current_change_seq()` reads `_persisted_seq` فقط (rpc_app.py:2778-2800).
- `with _changes_lock:` فقط (line 2799).
- **ملاحظة**: F-001 لا يُعَدِّل metrics endpoint — `_build_metrics_text` لا يَزال يَستَخدِم both locks (SRV-04).

## 20. F-010 — Auth on /health

### 20.1 Pre-fix problem
**Source**: rpc_app.py:1577-1580 (docstring).

**Quote**:
> "F-010 fix: now requires bearer token authentication like all other endpoints. Prevents unauthenticated version/error info leakage."

### 20.2 Fix
- `_check_auth(authorization)` في /health (line 1581).

## 21. R6-13 — DB init error visibility

### 21.1 Pre-fix problem
**Source**: rpc_app.py:1576 (comment).

**Quote**:
> "Connectivity probe + version negotiation (F-11) + init error (R6-13)."

### 21.2 Fix
- `set_init_error(message)` API (lines 223-232).
- `/health` returns `'error'` + `reason` لو init_err set (lines 1585-1591).
- `/rpc` returns 503 لو init_err set (lines 1626-1635).

## 22. F-11 — Version negotiation

### 22.1 Fix
- `version` field في /health payload (line 1587).
- Documented في docstring (line 1576).

## 23. error.md #31 — Metrics endpoint introduction

### 23.1 Pre-fix problem
**Source**: rpc_app.py:1427-1432 (comment).

**Quote**:
> "error.md #31 called out that the server has no metrics surface — outages are only visible via log-grep."

### 23.2 Fix
- `_build_metrics_text()` + `/metrics` endpoint (lines 1424-1570).

## 24. F-01 R3 — SHOW-SPY env-gating + audit script

### 24.1 Pre-fix problem
**Source**: scripts/audit_temporary_diagnostics.py:5-11 (docstring).

**Quote**:
> "Background: the SHOW-SPY block in main.py was committed as a 'TEMPORARY' diagnostic that logged at WARNING on every Show event in production. It survived multiple PR review rounds because (a) the marker was a free-form comment, not a structural gate, (b) WARNING-level logging made it look like normal code, and (c) no automated check ever flagged it. By the time the audit caught it, every operator's log file had weeks of SHOW-SPY noise burying real warnings."

### 24.2 Fix
- env-gating: `if os.environ.get('TRADEM_SHOW_SPY')` (main.py:2574).
- DEBUG-level: `logger.debug('SHOW-SPY: TOPLEVEL ...')` (main.py:2588).
- audit script (scripts/audit_temporary_diagnostics.py) — fourth defence layer.

## 25. Patch 1 (#23) — Sentry introduction

### 25.1 Source
- utils/sentry_setup.py:2 (header).
- main.py:2973-2991 (`_global_excepthook`).

### 25.2 Fix
- Opt-in error reporting (Sentry).
- PII scrub layers.
- Sentry forwarding من uncaught exceptions.

## 26. Patch 1 (#24) — DR drill introduction

### 26.1 Source
- scripts/dr_drill.py:3 (header).

### 26.2 Fix
- 5 smoke tests على آخر backup.
- Read-only on real backup.
- Windows Task Scheduler integration.

## 27. Batch 07 / Snake.md 6.7 — Scheduler Sentry forwarding

### 27.1 Pre-fix problem
**Source**: modules/scheduler.py:87-95 (docstring).

**Quote**:
> "Batch 07 / Snake.md 6.7: forward scheduler-job failures to Sentry. APScheduler's own EVENT_JOB_ERROR fires inside the worker thread but our local ``except Exception`` swallows the traceback before Python's top-level excepthook sees it — Sentry's default logging integration never gets a chance to upload the event."

### 27.2 Fix
- `_capture_scheduler_exception` wrapper (scheduler.py:86-103).

## 28. Batch 08 / Snake.md 7.12 — DR drill WAL/SHM siblings + checkpoint

### 28.1 Pre-fix problem
**Source**: scripts/dr_drill.py:153-157 (comment).

**Quote**:
> "Batch 08 / Snake.md 7.12: also copy sibling ``-wal`` / ``-shm`` when present. A backup taken by a naive file copy (not ``Connection.backup()``) is incomplete without these — ``integrity_check`` would still report OK on a pre-WAL snapshot, masking a corrupted dataset."

### 28.2 Fix
- WAL + SHM copy في run_drill (lines 158-171).
- WAL checkpoint TRUNCATE قَبل tests (lines 184-191).

## 29. Batch 08 / Snake.md 7.13 — DR drill stream copy

### 29.1 Pre-fix problem
**Source**: scripts/dr_drill.py:138-141 (comment).

**Quote**:
> "Batch 08 / Snake.md 7.13: stream the copy with ``shutil.copyfile`` instead of ``read_bytes``/``write_bytes``. A 2 GB backup previously had to fit in RAM twice; the streamed copy works in constant memory."

### 29.2 Fix
- `_shutil.copyfile` (line 144).

## 30. R4-8 — history_log.ip_address column + current_ip ContextVar

### 30.1 Source
- modules/history_db.py:25-30 (`current_user`، `current_ip` ContextVars).
- modules/history_db.py:27-30 (R4-8 docstring).
- tests/test_history_ip_logging.py (4 tests، قُرئ كاملاً).

### 30.2 Fix
- `current_ip: ContextVar[str | None] = ContextVar('current_ip', default=None)`.
- `ip_address` column في history_log table.
- RPC middleware sets ContextVar من `request.client.host`.

## 31. R2-9 — Belt-and-suspenders ContextVars في worker thread

### 31.1 Source
- rpc_app.py:1908-1919 (sets ContextVars داخل worker thread).
- rpc_app.py:1902 (docstring).

### 31.2 Fix
- ContextVars set داخل `_dispatch_sync` بدلاً من اعتماد فقط على anyio propagation.

## 32. BUG-06 / F-15 — AUDIT_LOG_FAILURE atomic latch

### 32.1 Pre-fix problem
**Source**: modules/history_db.py:203-210 (comment).

**Quote**:
> "BUG-06 FIX: latch _alert_shown atomically with the threshold check. Previous code (F-15) released the lock before publish(), allowing two concurrent failures to both observe _alert_shown=False and both publish → duplicate alert dialogs to the user."

### 32.2 Fix
- Latch under same lock acquisition as threshold check (lines 211-218).
- F-15 latch rollback على publish failure (lines 230-235).

## 33. F-07 follow-up — cleanup_old_records skip alerting

### 33.1 Pre-fix problem
**Source**: modules/history_db.py:44-50 (comment).

**Quote**:
> "F-07 follow-up (audit 2026-04-19): track consecutive cleanup_old_records skips so a 'soft leak' (history table never cleaned because a long-held writer keeps tripping the 120s timeout day after day) becomes visible instead of staying silent."

### 33.2 Fix
- `_consecutive_cleanup_skips` counter (history_db.py:51-53).
- After 3 skips → ERROR + DB_HEALTH_DEGRADED event (lines 643-663).
- Reset counter on successful cleanup (lines 729-736).

## 34. H-06 — Reset _alert_shown على success

### 34.1 Pre-fix problem
**Source**: modules/history_db.py:186-188 (comment).

**Quote**:
> "Reset failure counter AND alert flag on success (H-06) — without resetting _alert_shown, any future failure after recovery is silently swallowed, losing audit signal in a legal app."

### 34.2 Fix
- `_alert_shown = False` في success branch (line 191).

## 35. F-13 — _change_log monotonic_ts invariant

### 35.1 Pre-fix problem
**Source**: rpc_app.py:2680-2706 (comment + WARNING).

### 35.2 Fix
- WARNING log surfaces missing producer (lines 2697-2705).
- Graceful degradation — buggy producer functions، just without dedup (line 2693).

## 36. DIAG-HTTPS-2026-04-20 — Process-wide HTTP tracer

### 36.1 Source
- main.py:2403-2430 (process-wide install).
- modules/api_client.py:351-401 (client-side install).

### 36.2 Fix
- urllib3.connectionpool.HTTPConnectionPool._new_conn monkey-patched.
- non-loopback HTTP attempts logged ERROR with stack trace.
- Both intended temporary — "REMOVE this function and its call once the rogue caller is identified."

## 37. Issue 012 (Logging context) — UTC filename stamp

### 37.1 Source
- ui/settings_window.py:925-927 (comment).

### 37.2 Fix
- `utc_filename_stamp()` لـ diagnostic report filename (line 928).
- Avoids DST fall-back filename collisions.

## 38. Markers Quick Reference Table

من قراءة فعلية، Logging-relevant markers:

| Marker | Module/File | Issue Solved |
|--------|-------------|--------------|
| F-002 / F-003 | utils/logger.py | fail-loud setup_logging |
| F-008 | utils/logger.py:29-31 | mkdir moved من module-level |
| F-008 | utils/sentry_setup.py:158-226 | per-install salt (audit) |
| F-008 | utils/diagnostic.py:89-111 | redact_text exposed (2026-04-24) |
| MAIN-12 | utils/logger.py | own logger sentinel |
| LOG-01 | utils/logger.py:160-174 | rollover cooldown 10s + emergency 3× |
| MAIN-13 | utils/sentry_setup.py:94-98 | Sentry threads frames scrub |
| Batch 05 / 7.14 | utils/sentry_setup.py | free-text scrubber + include_local_variables |
| Batch 05 / 7.15 | utils/sentry_setup.py | defensive scrubber wrapper |
| Batch 05 / 7.19 | utils/diagnostic.py | path redaction map |
| Batch 07 / 6.7 | modules/scheduler.py:86-103 | scheduler Sentry forwarding |
| Batch 08 / 7.12 | scripts/dr_drill.py:153-191 | DR drill WAL/SHM + checkpoint |
| Batch 08 / 7.13 | scripts/dr_drill.py:138-144 | DR drill stream copy |
| Batch 08 / 7.17 | utils/logger.py:140-247 | retry rotation handler |
| Batch 08 / 7.18 | utils/logger.py:46-53 | setup_lock |
| R2-6 | utils/logger.py:27 + 326-353 | rpc.log channel |
| R6-14 | utils/logger.py:36-39 | threadName format |
| R7-5 | utils/diagnostic.py + rpc_app:1351 | diagnostic transport selector |
| F-01 R3 | main.py:2570-2594 + audit script | SHOW-SPY env-gating |
| F-044 / correct.md #11 | rpc_app.py:223-238 | atomic init_error |
| SRV-04 | rpc_app.py:1457-1473 | metrics lock-pair |
| F-001 | rpc_app.py:2778-2800 | current_change_seq via _persisted_seq |
| error.md #31 | rpc_app.py:1424 | metrics endpoint introduction |
| F-010 | rpc_app.py:1577-1581 | auth on /health |
| F-11 | rpc_app.py:1576 | version negotiation |
| R6-13 | rpc_app.py:223-238 + 1583-1592 + 1626-1635 | DB init error visibility |
| Patch 1 (#23) | utils/sentry_setup.py | Sentry introduction |
| Patch 1 (#24) | scripts/dr_drill.py | DR drill introduction |
| DIAG-HTTPS-2026-04-20 | main.py + api_client.py | non-loopback HTTP tracer |
| R2-9 | rpc_app.py:1908-1919 | belt-and-suspenders ContextVars |
| R4-8 | history_db.py:27-30 + ip_address column | history_log IP audit |
| BUG-06 / F-15 | history_db.py:203-235 | AUDIT_LOG_FAILURE atomic latch |
| F-07 follow-up | history_db.py:44-53 + 643-663 | cleanup_old_records skip alert |
| H-06 | history_db.py:186-191 | reset _alert_shown on success |
| F-13 | rpc_app.py:2680-2706 | _change_log monotonic_ts invariant |
| F-08 P4 Day 1 | rpc_app.py:1397-1401 + 1409-1412 | best-effort enrichment policy |
| Issue 012 | settings_window.py:925-927 | UTC filename stamp |

## 39. مَلاحظة عامَّة

كل marker يُمَثِّل bug أو weakness حُلَّ في commit مُحَدَّد. الأسماء تَكشف:
- **F-NN**: cross-cutting fixes (Foundation).
- **R-NN**: Release-related fixes.
- **MAIN-NN**: main.py-related fixes.
- **LOG-NN**: logger-specific fixes.
- **SRV-NN**: server-launcher specific.
- **TRY-NN**: tray-specific.
- **HI-NN**: hardening initiative.
- **CR-NN**: concurrency fixes.
- **G-NN**: graceful shutdown ordering.
- **H-NN**: handler/latch invariants.
- **PERF-NN**: performance fixes.
- **Batch NN**: bundled fixes.
- **Patch N #M**: numbered fixes.
- **Issue NNN**: GitHub-issue-style.
- **error.md #N**: error-doc-style.
- **correct.md #N**: corrections-doc-style.

في future، تَوحيد naming convention يُوصى به (mentioned in 11_boundary_violations.md).
