# 14 — Strengths (Load-Bearing Behaviors)

## 1. الغرض

تَوصيف ما يَعمَل بشكل صَحيح في current — السُلوكيات التي يَجِب أن تَنتقل إلى future كـ **مَطالب لا قابلة للتَفاوض**. كل entry مُسَتَنَد إلى قراءة فعلية للكود.

## 2. Strengths في Logger Setup

### 2.1 Idempotency + thread safety
**ما يَعمَل**: setup_logging() مَرَّتَين OR concurrent calls = same end-state، لا duplicate handlers.

**Source**: utils/logger.py:263 (lock) + 268-273 + 391-394 (sentinel).

**Why load-bearing**: Batch 08 / Snake.md 7.18 showed concurrent races duplicate handlers → every log line written twice، rotation halved.

### 2.2 Fail-loud startup
**ما يَعمَل**: LOGS_DIR creation OR no-handlers → LoggingSetupError + native MessageBoxW + sys.exit(1).

**Source**: utils/logger.py:283-294, 379-387 + main.py:2367-2400.

**Why load-bearing**: F-002/F-003 unification closed silent process death في frozen console=False builds.

### 2.3 At-least-one-observable invariant
**ما يَعمَل**: لا blind app — handler واحد على الأَقَل في root.

**Source**: utils/logger.py:379-387.

**Why load-bearing**: defensive against frozen console=False + AV-locked app.log scenarios.

### 2.4 Sentinel latched at END
**ما يَعمَل**: mid-init exception → sentinel stays False → next call retries.

**Source**: utils/logger.py:391-394.

**Why load-bearing**: MAIN-12 — partial init not falsely "completed".

### 2.5 LoggingSetupError NOT OSError
**ما يَعمَل**: subclass of RuntimeError (not OSError).

**Source**: utils/logger.py:103.

**Why load-bearing**: upstream `except OSError:` handlers cannot accidentally catch and silently fall through to "continue in degraded state". Pinned by `test_logging_setup_error_is_runtime_not_os_error`.

### 2.6 Side-effect-free imports
**ما يَعمَل**: `import utils.logger` لا يُنشِئ directory.

**Source**: utils/logger.py:29-31 (comment) + line 284 (mkdir inside setup_logging).

**Why load-bearing**: F-008 — testing safer، no module-load surprises.

## 3. Strengths في RPC Channel

### 3.1 Channel separation
**ما يَعمَل**: rpc.log منفصل عن app.log.

**Source**: utils/logger.py:27، 326-353.

**Why load-bearing**: R2-6 — RPC traffic at 10 users يُنتِج ~50 MB/day at INFO; لو يُلَوِّث app.log → rotation rate يَنفجِر.

### 3.2 propagate=False
**ما يَعمَل**: rpc_logger lا يَصِل root.

**Source**: utils/logger.py:349.

**Why load-bearing**: cleanest separation. Pinned by `test_rpc_logger_does_not_propagate`.

### 3.3 threadName في format
**ما يَعمَل**: concurrent worker traces قابِلَة للفَصل.

**Source**: utils/logger.py:36-39.

**Why load-bearing**: R6-14 — diagnostic value when multiple workers active.

### 3.4 Default WARNING + env-overridable
**ما يَعمَل**: production default مُحَدَّد (WARNING)، env override (RPC_LOG_LEVEL) لـ debugging.

**Source**: utils/logger.py:334.

**Why load-bearing**: production لا يُغرَق في INFO traces.

## 4. Strengths في Rotation

### 4.1 Retry rotation handler
**ما يَعمَل**: 5 retries × progressive backoff لـ Windows file locks.

**Source**: utils/logger.py:140-247.

**Why load-bearing**: Batch 08 / Snake.md 7.17 — Notepad/AV scan/Search indexer locks لا تَمنَع rotation indefinitely.

### 4.2 Cooldown after exhausted retries
**ما يَعمَل**: 10s suppression بَعد retry exhaustion.

**Source**: utils/logger.py:168.

**Why load-bearing**: LOG-01 — يَتَجَنَّب CPU thrash على chatty processes.

### 4.3 Emergency 3× override
**ما يَعمَل**: file > 3× maxBytes → attempt rollover حَتى أثناء cooldown.

**Source**: utils/logger.py:198-212.

**Why load-bearing**: LOG-01 — disk exhaustion protection.

## 5. Strengths في Sentry

### 5.1 Opt-in (no surprise upload)
**ما يَعمَل**: empty DSN OR error_reporting_enabled=False → no-op.

**Source**: utils/sentry_setup.py:254-256 + main.py:2278-2288.

**Why load-bearing**: privacy default — لا data sent بدون explicit consent.

### 5.2 Multi-layer PII scrub
**ما يَعمَل**: 6 layers في `_scrub_event_core`.

**Source**: utils/sentry_setup.py:64-117.

**Why load-bearing**: Sentry's structured fields لا تَلتَقِط free-text leaks.

### 5.3 include_local_variables=False
**ما يَعمَل**: SDK لا يَجمَع stack-frame locals.

**Source**: utils/sentry_setup.py:291.

**Why load-bearing**: Batch 05 / Snake.md 7.14 — primary defence ضِدّ frame-local leaks.

### 5.4 Defensive scrubber wrapper
**ما يَعمَل**: scrubber crash → minimal placeholder بَدَلاً من event drop.

**Source**: utils/sentry_setup.py:120-146.

**Why load-bearing**: Batch 05 / Snake.md 7.15 — preserves visibility while neutralising bug.

### 5.5 Per-install salt (256-bit)
**ما يَعمَل**: user.id غير-recoverable + غير-correlatable across deployments.

**Source**: utils/sentry_setup.py:158-226.

**Why load-bearing**: F-008 audit fix — closed dictionary recovery vulnerability.

### 5.6 Skip set_user على salt failure
**ما يَعمَل**: لا weak pseudonyms.

**Source**: utils/sentry_setup.py:236-239، 311-318.

**Why load-bearing**: explicit skip أفضل من unstable per-launch random.

### 5.7 capture_exception never crashes
**ما يَعمَل**: try/except حول كل sentry_sdk call.

**Source**: utils/sentry_setup.py:336-344.

**Why load-bearing**: Sentry SDK errors لا تُكسِر التَطبيق.

### 5.8 KeyboardInterrupt re-raised
**ما يَعمَل**: Ctrl+C يَعمَل في كِلا excepthook layers.

**Source**: main.py:558-560 + 2979-2981.

**Why load-bearing**: لا hijack لـ user interrupt signal.

### 5.9 KNOWN LIMITATION inline tripwire
**ما يَعمَل**: failed→initialized transition surfaced WARNING + tripwire instructions.

**Source**: main.py:2312-2321.

**Why load-bearing**: limitations explicit بَدَلاً من silent.

### 5.10 256-char regex bound
**ما يَعمَل**: free-text scrubber لا تَنفجِر على adversarial input.

**Source**: utils/sentry_setup.py:50-52.

**Why load-bearing**: defensive bound يَمنَع catastrophic regex.

## 6. Strengths في Diagnostic

### 6.1 Transport-agnostic payload
**ما يَعمَل**: نَفس payload في 3 modes.

**Source**: utils/diagnostic.py:114-141.

**Why load-bearing**: R7-5 — UI لا يَعرِف الـ transport.

### 6.2 Path redaction longest-first + case-insensitive + idempotent
**ما يَعمَل**: 3 properties معاً.

**Source**: utils/diagnostic.py:26-86.

**Why load-bearing**: Batch 05 / Snake.md 7.19 — Windows username لا يَتَسَرَّب من screenshots/reports.

### 6.3 redact_text exposed for UI manual reports
**ما يَعمَل**: settings_window manual report تَمُرّ عبر نَفس redaction engine.

**Source**: utils/diagnostic.py:89-111 + settings_window.py:921-922.

**Why load-bearing**: F-008 (2026-04-24) — closed manual report bypass. AST guard test.

### 6.4 Best-effort enrichment
**ما يَعمَل**: DB/backup/RPC log probe failure لا تَكسِر payload.

**Source**: rpc_app.py:1378-1379, 1396-1401, 1408-1412.

**Why load-bearing**: F-08 P4 Day 1 — payload remains partial-but-readable.

### 6.5 Recursive walking
**ما يَعمَل**: nested dicts/lists/tuples كُلّها redacted.

**Source**: utils/diagnostic.py:73-79.

**Why load-bearing**: deep payload structures مَحمِيَّة.

### 6.6 Non-string preservation
**ما يَعمَل**: ints/floats/None/bools pass through.

**Source**: utils/diagnostic.py:79.

**Why load-bearing**: payload type integrity preserved.

## 7. Strengths في Metrics + Health

### 7.1 SRV-04 lock-pair atomic snapshot
**ما يَعمَل**: scraper لا يَرى inconsistent (seq, log_size).

**Source**: rpc_app.py:1457-1473.

**Why load-bearing**: pre-fix monitoring alerts على healthy server.

### 7.2 F-044 atomic init_error read
**ما يَعمَل**: status + reason consistent في /health + /rpc.

**Source**: rpc_app.py:235-238 + 1584 + 1626.

**Why load-bearing**: correct.md #11 — status/reason can't disagree.

### 7.3 R6-13 init error propagation
**ما يَعمَل**: server up + DB broken = 503 على /rpc + status='error' على /health.

**Source**: rpc_app.py:1583-1592 + 1626-1635.

**Why load-bearing**: clients fail-loud بَدَلاً من silent partial degradation.

### 7.4 Auth-gated 3 endpoints
**ما يَعمَل**: bearer token required.

**Source**: rpc_app.py:1419, 1565, 1581.

**Why load-bearing**: F-010 — version + diagnostic + metrics لا تَكشَف بدون credentials.

### 7.5 Best-effort metrics
**ما يَعمَل**: disk_usage failure لا تَكسِر metrics endpoint.

**Source**: rpc_app.py:1547-1548.

**Why load-bearing**: metrics endpoint never breaks.

### 7.6 OpenMetrics-compatible format
**ما يَعمَل**: standard scrapers يَستَطيعون parse.

**Source**: rpc_app.py:1438-1444 + 1550-1552.

**Why load-bearing**: لا custom format لـ scrapers.

### 7.7 No new counters in metrics
**ما يَعمَل**: gauges تَستَخدِم موجود state — لا overhead على hot paths.

**Source**: rpc_app.py:1429-1431.

**Why load-bearing**: metrics surface صيانتها رخيصة.

## 8. Strengths في Excepthook + Sentry Init

### 8.1 Two-stage excepthook
**ما يَعمَل**: exceptions في import time + post-wiring كِلاهُما captured.

**Source**: main.py:551-568 + 2976-2991.

**Why load-bearing**: لا silent crashes في any phase.

### 8.2 Explicit outcome state machine
**ما يَعمَل**: Sentry init outcome string clear (deferred/failed/skipped/initialized).

**Source**: main.py:2250-2301.

**Why load-bearing**: operator يَعرِف لماذا Sentry لم يُفَعَّل.

### 8.3 Selective outcome logging
**ما يَعمَل**: deferred → DEBUG، failed → WARNING، failed→initialized → KNOWN LIMITATION WARNING.

**Source**: main.py:2304-2322.

**Why load-bearing**: noise reduction — deferred (first launch) is normal.

### 8.4 LoggingSetupError fatal path uses native UI
**ما يَعمَل**: لو logger يَفشَل، user يَرى native MessageBoxW (لا QMessageBox، لا logger.critical).

**Source**: main.py:2367-2400.

**Why load-bearing**: لا dependency loop (logger يَكتُب لـ نَفسه عند فَشَل).

## 9. Strengths في Audit Script

### 9.1 Process-level safety net
**ما يَعمَل**: 3 patterns مَكشوفَة عبر CI.

**Source**: scripts/audit_temporary_diagnostics.py:53-79.

**Why load-bearing**: F-01 R3 — TEMPORARY/SPY/DEBUG markers لا تَهرُب.

### 9.2 No escape hatch
**ما يَعمَل**: لا `# noqa: TEMPDIAG`.

**Source**: scripts/audit_temporary_diagnostics.py:36-38.

**Why load-bearing**: avoids creating new noise to grep for.

### 9.3 Multi-line stderr lookahead
**ما يَعمَل**: legitimate `print(file=sys.stderr)` على multiple lines لا يُلَوَّن.

**Source**: scripts/audit_temporary_diagnostics.py:104-120.

**Why load-bearing**: false-positive reduction.

### 9.4 main.py NOT exempt
**ما يَعمَل**: entry point still scanned.

**Source**: scripts/audit_temporary_diagnostics.py:126.

**Why load-bearing**: SHOW-SPY originally lived في main.py.

### 9.5 Cheap to maintain
**ما يَعمَل**: substring + regex، لا AST.

**Source**: scripts/audit_temporary_diagnostics.py:35.

**Why load-bearing**: لا fragile AST upgrades.

## 10. Strengths في DR Drill

### 10.1 Read-only on real backup
**ما يَعمَل**: scratch copy قَبل open.

**Source**: scripts/dr_drill.py:136-144.

**Why load-bearing**: corrupt backup لا يُمكِن إتلافه أَكثر.

### 10.2 Constant memory copy
**ما يَعمَل**: 2GB backup لا تُفَجِّر RAM.

**Source**: scripts/dr_drill.py:144 (`_shutil.copyfile`).

**Why load-bearing**: Batch 08 / Snake.md 7.13.

### 10.3 WAL/SHM siblings copied
**ما يَعمَل**: naive file copy backup يُتَحَقَّق منه correctly.

**Source**: scripts/dr_drill.py:158-171.

**Why load-bearing**: Batch 08 / Snake.md 7.12 — pre-fix integrity check passed على pre-WAL snapshot، masking corruption.

### 10.4 WAL checkpoint TRUNCATE
**ما يَعمَل**: integrity check يَرى actual post-checkpoint state.

**Source**: scripts/dr_drill.py:184.

**Why load-bearing**: forces WAL replay قَبل tests.

### 10.5 Distinct exit codes
**ما يَعمَل**: scheduler يُمَيِّز success/failure/no-backup.

**Source**: scripts/dr_drill.py:258, 261, 275.

**Why load-bearing**: 0/1/2 distinct codes.

### 10.6 5 smoke tests baseline
**ما يَعمَل**: integrity + schema + cases + FTS + joins.

**Source**: scripts/dr_drill.py:99-105.

**Why load-bearing**: تَغَيُّر any one breaks DR drill — early signal.

## 11. Strengths في Audit Trail (history_db، touched-by Logging)

### 11.1 BUG-06 atomic latch لـ AUDIT_LOG_FAILURE
**ما يَعمَل**: 2 concurrent failures لا تُسَبِّبان duplicate alerts.

**Source**: modules/history_db.py:203-235.

**Why load-bearing**: legal app — duplicate alerts confuse user.

### 11.2 F-15 latch rollback على publish failure
**ما يَعمَل**: لو publish fails، next failure can attempt again.

**Source**: modules/history_db.py:230-235.

**Why load-bearing**: preserves F-15 intent.

### 11.3 H-06 reset on success
**ما يَعمَل**: recovery clears alert flag.

**Source**: modules/history_db.py:186-191.

**Why load-bearing**: future failure after recovery surfaces مَرَّة جَديدة.

### 11.4 F-07 follow-up cleanup skip alerting
**ما يَعمَل**: 3 consecutive cleanup skips → ERROR + DB_HEALTH_DEGRADED.

**Source**: modules/history_db.py:643-663.

**Why load-bearing**: silent leak detection — operators see actually broken.

### 11.5 R4-8 history_log.ip_address column
**ما يَعمَل**: audit-trail trust model.

**Source**: modules/history_db.py:27-30 + tests.

**Why load-bearing**: legal forensics — who edited from where.

## 12. Strengths في Cross-Layer Coordination

### 12.1 Sentry forwarding from 2 sources
**ما يَعمَل**: main excepthook + scheduler wrapper.

**Source**: main.py:2978-2989 + scheduler.py:86-103.

**Why load-bearing**: covers both main-thread + worker-thread crashes.

### 12.2 Defensive imports داخل function bodies
**ما يَعمَل**: utils/diagnostic.py imports server/modules داخل function (not module top).

**Source**: utils/diagnostic.py:122, 129, 138.

**Why load-bearing**: defer-loading يَتَجَنَّب circular imports + import-time errors.

### 12.3 event_bus emission for cross-cutting events
**ما يَعمَل**: AUDIT_LOG_FAILURE + DB_HEALTH_DEGRADED via event_bus.

**Source**: history_db.py:222-229 + 654-662.

**Why load-bearing**: decoupling — Database لا يُلامِس tray مُباشَرَة.

## 13. ما يَجِب أن يَنتَقِل سلوكياً (Must Preserve)

من القراءة الفِعليَّة:

### 13.1 الإصرار على fail-loud startup
LOG-INV-03: لو logger يَفشَل، fail loud (not silent).

### 13.2 الإصرار على at-least-one-observable
LOG-INV-04: لا blind app.

### 13.3 الإصرار على propagate=False لـ rpc logger
LOG-INV-06: RPC channel لا يُلَوِّث app.log.

### 13.4 الإصرار على PII scrub multi-layer
SENT-INV-02: 6 layers — keys + free-text + locals + frames + threads + breadcrumbs.

### 13.5 الإصرار على per-install salt
SENT-INV-05: 256-bit، per-machine، لا public-literal fallback.

### 13.6 الإصرار على skip set_user على salt failure
SENT-INV-06: لا weak pseudonyms.

### 13.7 الإصرار على defensive scrubber wrapper
SENT-INV-04: scrubber crash → minimal placeholder، لا event drop.

### 13.8 الإصرار على KeyboardInterrupt preservation
HOOK-INV-02: في كِلا excepthook layers.

### 13.9 الإصرار على Sentry forward never crashes app
HOOK-INV-03: try/except حول كل sentry_sdk call.

### 13.10 الإصرار على path redaction longest-first + idempotent + case-insensitive
DIAG-INV-02 + DIAG-INV-08.

### 13.11 الإصرار على redact_text public لـ UI
DIAG-INV-03: AST-guarded.

### 13.12 الإصرار على atomic init_error read
HEALTH-INV-01: F-044.

### 13.13 الإصرار على lock-pair في metrics
METR-INV-01: SRV-04.

### 13.14 الإصرار على auth-gated HTTP surfaces
HEALTH-INV-03 + METR-INV-05.

### 13.15 الإصرار على audit script CI integration
F-01 R3 — process-level safety net.

### 13.16 الإصرار على DR drill read-only + WAL/SHM + checkpoint
DRD-INV-01, DRD-INV-03, DRD-INV-04.

## 14. مَلاحظات للمستقبل

### 14.1 ما يَنتَقِل سلوكياً
- جَميع 50+ load-bearing behaviors المَوصوفَة أعلاه.
- 16 must-preserve invariants (§13).

### 14.2 ما لا يَنتَقِل بشَكله الحالي

- Module-level globals (`_logger_initialized`, `_enabled`, `_release`, `_SENTRY_INIT_LAST_OUTCOME`).
- Manual `globals()['_logger_initialized'] = True`.
- 2-stage excepthook chain via `_previous_excepthook` / `_original_excepthook`.
- env-driven flags (`RPC_LOG_LEVEL`, `TRADEM_SHOW_SPY`, `TRADEM_SENTRY_SALT`, `TRADEM_ENV`).
- Direct path imports من UI/server.
- DR drill يَتَجاوَز utils.logger.
- DIAG-HTTPS mirrored بين main + api_client.
- Audit script self-exemption by filename string.
- Best-effort try/pass (silent skip).
