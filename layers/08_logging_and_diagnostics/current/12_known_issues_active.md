# 12 — Known Issues (Active) + Tripwires + Gaps

## 1. الغرض

تَوصيف القضايا التي **لم تُحَل بعد** في current، KNOWN LIMITATIONs مع tripwires، gaps في التَوثيق/الاختبار. كل entry مُسَتَنَد إلى قراءة فعلية.

## 2. KNOWN LIMITATIONs (مَوصوفَة inline في الكود)

### 2.1 LIM-SENT-01 — Sentry SDK partial-state verification
**القضية**: app-level retry state machine لا يَتَحَقَّق من partial sentry-sdk state بَعد failed init.

**Source**: 
- main.py:2258-2262 (`_maybe_initialize_sentry` docstring).
- main.py:2312-2321 (`_log_sentry_init_outcome` WARNING).

**Quote من الكود**:
> "KNOWN LIMITATION: this helper governs when the application MAY try `sentry_setup.initialize()`, but it does not introspect the underlying SDK's internal state after a failed attempt."

**Tripwire (inline)**:
> "Tripwire: if failed→initialized transitions recur in bug reports, add explicit SDK-state verification or a guarded singleton init."

**حالة current**: documented limitation + tripwire instructions في WARNING log.

### 2.2 LIM-LOG-01 — Cooldown reduction may miss long lock cases
**القضية**: `_ROLLOVER_COOLDOWN_SECONDS = 10.0` (reduced from 60s pre-LOG-01).

**Source**: utils/logger.py:160-167.

**Quote**:
> "10s is short enough to recover quickly, long enough that the retry loop (at ~0.5s total) does not re-enter immediately, and matches the typical clear time of every-day lock holders we've observed in production (Defender, Explorer preview, open-in-notepad)."

**Tripwire**: emergency 3× override (line 174) — لو file > 3× maxBytes أثناء cooldown، attempt مرة إضافية.

### 2.3 LIM-DR-01 — DR drill يَتَجاوَز utils.logger
**القضية**: `scripts/dr_drill.py:44-47` يَستَخدِم `logging.basicConfig` خاصاً به.

**Source**: scripts/dr_drill.py:44-48.

**حالة current**: intentional لـ standalone script execution (Windows Task Scheduler). يَكسِر "central logging" assumption.

### 2.4 LIM-DIAG-HTTPS-01 — Tracer mirroring
**القضية**: DIAG-HTTPS موجود في 2 أَماكِن مع 2 sentinels مُختَلِفَة.

**Source**:
- main.py:2403-2430 (process-wide، `_GLOBAL_HTTP_TRACE`).
- api_client.py:351-401 (client-side، `_DIAG_HTTPS_TRACE_INSTALLED`).

**Quote**:
> "REMOVE this function and its call once the rogue caller is identified." (api_client.py:371)

**حالة current**: intentional temporary diagnostic — يَنتَظِر identification of "rogue caller".

### 2.5 LIM-SHOW-SPY-01 — Tracer pattern enforcement via audit script only
**القضية**: SHOW-SPY env-gating + DEBUG-level enforcement يَعتَمِد على `audit_temporary_diagnostics.py` يَعمَل في CI.

**Source**:
- main.py:2570-2594 (SHOW-SPY install).
- scripts/audit_temporary_diagnostics.py (audit script).

**Tripwire**: audit script `_LOGGER_BAD_PATTERNS` regex.

**حالة current**: لو CI doesn't run audit، pattern يُمكِن أن يَتَكَرَّر.

### 2.6 LIM-SENT-02 — Sentry single-call init pattern
**القضية**: `_maybe_initialize_sentry()` يُستَدعى single call في main() (main.py:2473).

**Source**: من قراءة فعلية للـ slices المَوجودة [قُرئ جزئياً — قد يَكون هناك call ثاني داخل `_handle_first_run` لم أَرَه].

**حالة current**: لو first launch (لا config) → outcome `'deferred:no-config-yet'`. لا retry حالياً مَوصوفاً في الكود الذي قَرَأته. [يحتاج تحقق إضافي].

### 2.7 LIM-METR-01 — Metrics endpoint reads internal locks
**القضية**: `_build_metrics_text` يَقرأ 9 internal locks مُباشَرَة.

**Source**: rpc_app.py:1424-1552.

**Tripwire**: لو internal lock structure يَتَغَيَّر، metrics endpoint يَكسِر.

**حالة current**: SRV-04 fix (lines 1457-1473) مُحَدَّد inline.

### 2.8 LIM-DIAG-01 — Best-effort enrichment silent skip
**القضية**: payload enrichment failures (DB، backups، RPC log) silent.

**Source**: rpc_app.py:1396-1401، 1408-1412.

**Quote**:
> "F-08 P4 Day 1 (2026-04-19): justified per P4_POLICIES.md rule 2."

**حالة current**: justified per policy. operator لا يَرى لماذا fields ناقصة.

### 2.9 LIM-AUDIT-01 — Audit script multi-line gaps
**القضية**: regex `_LOGGER_BAD_PATTERNS` يَلتَقِط single-line logger calls فقط.

**Source**: scripts/audit_temporary_diagnostics.py:63-67.

**Tripwire**: multi-line logger calls + concatenated f-strings قد تَهرُب [يحتاج تحقق — لم أَرَ test يُؤَكِّد هذا].

### 2.10 LIM-AUDIT-02 — Self-exemption hardcoded by filename
**القضية**: `if 'audit_temporary_diagnostics' in rel:` (lines 158، 169).

**حالة current**: لو الملف أُعيد تَسميَتُه، self-exemption يَنكَسِر.

## 3. Tripwires (متى يَنكَسِر النِظام)

### 3.1 TW-01 — setup_logging called قَبل main() boot
**Symptom**: handlers لا تُثَبَّت.

**Cause**: external code يَستَدعي logger قَبل main step 1.

**Mitigation**: MAIN-12 sentinel — second call return clean.

### 3.2 TW-02 — Third-party basicConfig() قَبل setup_logging
**Symptom**: pre-fix MAIN-12، root_logger.handlers check يَسكُت our setup.

**Mitigation**: MAIN-12 own sentinel `_logger_initialized` — يَتَجاوَز `root_logger.handlers` check.

### 3.3 TW-03 — Sentry SDK without include_local_variables (older)
**Symptom**: frame locals (row dicts) leaked إلى Sentry.

**Mitigation**: defensive scrubber wrapper + frame.vars scrub في `_scrub_frames`.

**Source**: sentry_setup.py:288-298.

### 3.4 TW-04 — Sentry scrubber crash
**Symptom**: pre-fix Batch 05 / Snake.md 7.15، event drop entirely.

**Mitigation**: try/except wrapper → minimal placeholder event.

**Source**: sentry_setup.py:120-146.

### 3.5 TW-05 — DR drill on naive file copy backup
**Symptom**: integrity check passes على pre-WAL snapshot، masking corruption.

**Mitigation**: WAL/SHM siblings copy + WAL checkpoint TRUNCATE (Batch 08 / Snake.md 7.12).

**Source**: scripts/dr_drill.py:158-191.

### 3.6 TW-06 — Sentry user.id correlatable across deployments
**Symptom**: pre-F-008، public-literal salt → dictionary recovery.

**Mitigation**: per-install 256-bit salt + AST guard test.

**Source**: sentry_setup.py:158-226 + tests/test_F008_sentry_salt_per_install.py:47-90.

### 3.7 TW-07 — Diagnostic report leaks Windows username
**Symptom**: pre-F-008 (2026-04-24)، settings_window manual report bypassed redaction.

**Mitigation**: `redact_text` exposed + AST guard test.

**Source**: utils/diagnostic.py:89-111 + tests/test_F008_diagnostic_redaction.py:147-187.

### 3.8 TW-08 — Metrics scraper reads inconsistent (seq, log_size)
**Symptom**: pre-SRV-04، scraper observes `seq > log_size` مُؤَقَّتاً.

**Mitigation**: lock-pair (`_persist_lock + _changes_lock`).

**Source**: rpc_app.py:1457-1473.

### 3.9 TW-09 — /health status + reason inconsistent
**Symptom**: pre-F-044، scraper reads init_err mid-clear.

**Mitigation**: F-044 atomic read under `_init_error_lock`.

**Source**: rpc_app.py:235-238 + 1584.

### 3.10 TW-10 — F-13 invariant violation (missing monotonic_ts)
**Symptom**: dedup window treats missing as `-inf` → silent disable.

**Mitigation**: WARNING log surfaces missing producer (rpc_app.py:2697-2705).

### 3.11 TW-11 — RPC log buried under app.log noise
**Symptom**: pre-R2-6، RPC traffic flooded app.log → rotation accelerated.

**Mitigation**: separate channel + propagate=False + 50MB × 10 backups.

### 3.12 TW-12 — Concurrent setup_logging duplicates handlers
**Symptom**: pre-Batch 08 / Snake.md 7.18، 2 threads pass guard → handler set duplicated → every log line written twice.

**Mitigation**: `_setup_lock` يُحاط بكامل init.

### 3.13 TW-13 — Rollover doRollover thrash
**Symptom**: PermissionError on every emit → 5 retries × 100ms = ~500ms × emits/second = CPU burn.

**Mitigation**: cooldown 10s armed بَعد exhausted retries (LOG-01).

### 3.14 TW-14 — Audit log silent failure
**Symptom**: `history_db.log()` swallowing exceptions، user has no signal.

**Mitigation**: AUDIT_LOG_FAILURE event after 3 consecutive (BUG-06 atomic latch).

### 3.15 TW-15 — Cleanup-old-records silent skip streak
**Symptom**: long-held writer لا يُطلِق lock → cleanup skipped indefinitely.

**Mitigation**: F-07 follow-up — DB_HEALTH_DEGRADED على 3 consecutive skips.

## 4. Gaps في التَوثيق

### 4.1 GAP-01 — Sentry init outcome state machine لا diagram
documented in prose. لا state diagram.

### 4.2 GAP-02 — Excepthook chain order لا diagram
2-hook chain mechanics في prose only.

### 4.3 GAP-03 — Cross-layer ownership map غير-مَوَثَّق رَسمياً
ownership of /diagnostic، /metrics، /health، DIAG-HTTPS، history_db audit — كُلّها mentioned inline لكن لا canonical doc.

### 4.4 GAP-04 — DR drill scheduling غير-مُوَثَّق
الـ docstring يُشير `scripts/install_dr_drill_task.ps1` لكن لم أتَحَقَّق منه [يحتاج تحقق].

### 4.5 GAP-05 — Tray subscribers لـ events
AUDIT_LOG_FAILURE + DB_HEALTH_DEGRADED — tray subscribers غير-مَوَثَّقَة في slices المَقروءَة [يحتاج تحقق].

### 4.6 GAP-06 — Sentry environment selection
`os.environ.get('TRADEM_ENV', 'development')` (main.py:2295) — لا formal documentation لـ valid values + how operators set them.

### 4.7 GAP-07 — _SENSITIVE_KEYS update procedure
لو new payload field added، MUST be added — لكن لا documented procedure.

### 4.8 GAP-08 — Redaction map update procedure
لو new env path-style var added، MUST be added — لكن لا documented procedure.

## 5. Gaps في الاختبار

### 5.1 GAP-T-01 — لا integration test لـ /diagnostic, /metrics, /health endpoints surfaces
[يحتاج تحقق — لم أَرَ tests خاصة لـ endpoints في tests folder قَرَأتها].

### 5.2 GAP-T-02 — لا fuzz tests لـ scrubber regex
SENT-INV-09 (256-char bound) — لا adversarial input fuzz tests مَوصوفَة.

### 5.3 GAP-T-03 — لا integration test لـ DR drill script
لا direct integration test لـ scripts/dr_drill.py في tests folder قَرَأتها [يحتاج تحقق].

### 5.4 GAP-T-04 — لا integration test لـ audit script
[يحتاج تحقق].

### 5.5 GAP-T-05 — لا multi-line audit script test
GAP في detection لـ multi-line logger calls.

### 5.6 GAP-T-06 — لا test لـ excepthook chain order
both module-level + main-level chain behavior [يحتاج تحقق].

### 5.7 GAP-T-07 — لا test لـ KNOWN LIMITATION transition (failed→initialized)
[يحتاج تحقق — قد يَكون في test_main_role_branching].

### 5.8 GAP-T-08 — لا test لـ DIAG-HTTPS sentinel idempotency
both `_GLOBAL_HTTP_TRACE` + `_DIAG_HTTPS_TRACE_INSTALLED` — لا test يَتَأَكَّد كِلاهُما يَعملان معاً.

## 6. Issues مَفتوحَة (Logging-relevant)

### 6.1 ISSUE-LOG-01 — DIAG-HTTPS rogue caller identification
**حالة**: `REMOVE this function and its call once the rogue caller is identified.` (api_client.py:371).

**حالة current**: tracer مُثَبَّت + يَنتَظِر identification.

### 6.2 ISSUE-LOG-02 — main.py monolithic
**حالة**: 3,015 سطر يَحتَوي على Logging-flavored code (excepthook + Sentry init + DIAG-HTTPS + SHOW-SPY + LoggingSetupError fatal handler).

### 6.3 ISSUE-LOG-03 — _build_diagnostic_payload في rpc_app
**حالة**: structured payload concern في Communication file.

### 6.4 ISSUE-LOG-04 — Metrics endpoint coupling to internal locks
**حالة**: 9 manual lock acquisitions يَكشِفون abstraction.

### 6.5 ISSUE-LOG-05 — Audit log alert mechanism في Database file
**حالة**: history_db emits AUDIT_LOG_FAILURE + DB_HEALTH_DEGRADED — Logging-flavored alerts.

### 6.6 ISSUE-LOG-06 — KNOWN LIMITATION: Sentry partial-state
**حالة**: documented + tripwire — yet to be addressed.

### 6.7 ISSUE-LOG-07 — Duplicate report assembly
**حالة**: rpc_app + settings_window — content overlap عالي.

### 6.8 ISSUE-LOG-08 — dr_drill يَتَجاوَز utils.logger
**حالة**: intentional لـ standalone، لكن inconsistent مع central logging.

## 7. Cross-Layer Issues

### 7.1 CLI-LOG-01 — Logging ↔ Communication shared rpc_app
ownership نِهائية لـ /diagnostic، /metrics، /health = غير-مَحسوم.

### 7.2 CLI-LOG-02 — Logging ↔ Lifecycle shared excepthook + Sentry init + tracers
ownership نِهائية لـ DIAG-HTTPS، SHOW-SPY، _global_excepthook = غير-مَحسوم.

### 7.3 CLI-LOG-03 — Logging ↔ Database history_db audit ownership
ownership audit storage vs observability = غير-مَحسوم.

### 7.4 CLI-LOG-04 — Logging ↔ UI direct path imports
settings_window imports `LOG_PATH`، `DB_PATH`، `BACKUPS_DIR`، `BASE_DIR` مُباشَرَة.

### 7.5 CLI-LOG-05 — Logging ↔ Configuration DSN + flag + salt
- DSN + error_reporting_enabled في app_config.json.
- sentry_user_salt في local_settings.json.
- env vars (TRADEM_SENTRY_SALT، TRADEM_ENV).

## 8. مَلاحظات للمستقبل

### 8.1 ما يَجِب الحَل في future (مَرَشَّحات)

- main.py refactor (ISSUE-LOG-02).
- _build_diagnostic_payload ownership (ISSUE-LOG-03).
- Metrics endpoint coupling (ISSUE-LOG-04).
- Audit log alert ownership (ISSUE-LOG-05).
- KNOWN LIMITATION (ISSUE-LOG-06).
- Duplicate report assembly (ISSUE-LOG-07).

### 8.2 ما يُمكِن قَبوله (KNOWN LIMITATIONs مَقبولة)

- Sentry partial-state limitation — مَوَثَّق + tripwire.
- LOG-01 cooldown 10s — measured + emergency override.
- DR drill bypass utils.logger — intentional standalone.
- DIAG-HTTPS mirror — temporary diagnostic، يَنتَظِر removal.

### 8.3 ما يَحتاج قَرار (open decisions)

- ownership نِهائية لـ /diagnostic، /metrics، /health.
- ownership نِهائية لـ history_db (audit storage vs observability).
- شَكل observability في future (unified surface أم 4 separate concerns؟).
- شَكل DIAG-HTTPS بَعد removal (cleanup أم abstraction shared؟).
- هل integration tests لـ endpoints + DR drill + audit script يَدخُلون scope؟
