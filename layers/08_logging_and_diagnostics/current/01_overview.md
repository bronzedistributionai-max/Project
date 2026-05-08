# 01 — Overview — Logging and Diagnostics Layer

## 1. الغرض

تَوصيف نِطاق الطبقة + 5 surfaces رَئيسية + scope (ما تَملِكه + ما لا تَفعَله).

## 2. الفكرة الأساسية

طبقة Logging and Diagnostics = خدمة أَفقية داعمة. تُقَدِّم 5 surfaces مُتَكامِلَة:

1. **Application Logging** — `app.log` rotating file + stderr console.
2. **RPC Traffic Logging** — `rpc.log` separate channel مع threadName.
3. **Error Reporting** — opt-in Sentry forwarding مع PII scrub.
4. **Diagnostic Surfaces** — structured payload + path-redacted text reports + audit script + DR drill.
5. **Health + Metrics Surfaces** — touched-by Communication، تُكَشِف state للـ external observers.

## 3. مَسؤوليات الطبقة (ما تَملِكها)

من قراءة فعلية للكود:

### 3.1 root logger initialization
- `setup_logging()` في `utils/logger.py` — يُستَدعى مَرَّة واحدة من main.py.
- يُثَبِّت RotatingFileHandler لـ `app.log` (5MB × 4 = 20MB، utils/logger.py:41-42).
- يُثَبِّت StreamHandler لـ stderr عند توفره (utils/logger.py:356-360).
- يُثَبِّت rpc.log handler منفصل (utils/logger.py:332-353).
- "at least one observable handler" invariant (utils/logger.py:379-387).

### 3.2 RPC channel separation
- `rpc.log` ـ separate file (50MB × 10 = 550MB، utils/logger.py:43-44).
- `propagate=False` على rpc_logger (utils/logger.py:349).
- threadName في format (utils/logger.py:37-39، R6-14).
- Default level WARNING، env override `RPC_LOG_LEVEL` (utils/logger.py:334).

### 3.3 Sentry error reporting (opt-in)
- `utils/sentry_setup.py` — يَتَطَلَّب `error_reporting_enabled: true` + non-empty DSN في app_config.json.
- PII scrub في 6 طَبَقات (sentry_setup.py:64-117):
  1. drop request body + query string (lines 67-70).
  2. redact extra keys في `_SENSITIVE_KEYS` (lines 72-76).
  3. redact breadcrumb data keys (lines 79-83).
  4. scrub breadcrumb messages free-text (lines 87-88).
  5. scrub exception value + stacktrace frame.vars + threads frame.vars (lines 99-111).
  6. scrub logentry message free-text (lines 113-115).
- per-install salt (256-bit `secrets.token_hex(32)`، sentry_setup.py:202-203).
- `include_local_variables=False` (sentry_setup.py:291).
- defensive scrubber wrapper — scrubber crash → minimal placeholder (sentry_setup.py:120-146).

### 3.4 Diagnostic facade + path redaction
- `utils/diagnostic.py:fetch()` — transport selector (in-process أو HTTP حَسب role).
- `_build_redaction_map()` — BASE_DIR + LOCALAPPDATA + APPDATA + USERPROFILE + HOME → tokens (lines 26-50).
- `_redact_value()` recursive walker (lines 53-79).
- `redact_text(text)` — public helper للـ UI manual reports (F-008، 2026-04-24، lines 89-111).
- longest-first sort (line 49) + case-insensitive replace (lines 64-71).

### 3.5 Process-level audit gate
- `scripts/audit_temporary_diagnostics.py` — F-01 R3 follow-up.
- Detects 3 patterns: `_TEMP_MARKERS`، `_LOGGER_BAD_PATTERNS`، `_PRINT_PATTERN` (lines 53-79).
- Multi-line stderr lookahead لـ legitimate stderr prints (`_print_uses_stderr`، lines 104-120).
- Self-exemption + tests/scripts pass (lines 158-159، 100-101).
- 3 modes: human، `--json`، `--quiet` (lines 217-225).

### 3.6 DR backup drill
- `scripts/dr_drill.py` — Patch 1 #24.
- 5 smoke tests: integrity, schema_version (≥1), cases_not_empty, fts_available, join_statuses (lines 99-105).
- Stream copy (`shutil.copyfile`، Batch 08 / Snake.md 7.13، line 144).
- WAL + SHM siblings copy (Batch 08 / Snake.md 7.12، lines 158-171).
- WAL checkpoint TRUNCATE قَبل الاختبارات (lines 183-191).

## 4. ما لا تَفعَله الطبقة (Closed by Default)

من نَصّ `00_INITIAL_LAYER_MAP.md` السطر 127-128:

- ❌ لا تُطَبِّق business rules.
- ❌ لا تُخَزِّن business data (audit log = boundary case، يَحتاج حسم).
- ❌ لا تَعرِض UI elements مُباشَرَة.
- ❌ لا تَتَّخِذ قَرارات تَخُصّ طبقات أخرى.

## 5. الـ 5 Surfaces — جَدول مُلَخَّص

| Surface | Owner | File | Public Entry |
|---------|-------|------|--------------|
| Application Logging | Logging (Core) | `utils/logger.py` | `setup_logging()`، `get_logger()`، `get_log_size_info()` |
| RPC Traffic Logging | Logging (Core) | `utils/logger.py` (channel)، rpc_app.py (consumer) | `logging.getLogger('rpc')` |
| Error Reporting | Logging (Core) | `utils/sentry_setup.py` | `initialize()`، `is_enabled()`، `capture_exception()` |
| Diagnostic Surface | Logging (Core) + Communication (touched-by) | `utils/diagnostic.py` (facade) + `rpc_app.py:_build_diagnostic_payload` (transport) + ui/settings_window.py (text report) | `utils.diagnostic.fetch()`، `redact_text()` |
| Health + Metrics | Communication (Core) — Logging consumes | `rpc_app.py:_build_metrics_text + /health + /metrics` | HTTP endpoints |

## 6. الـ Modes (3) — Surface Availability

| Mode | app.log | rpc.log | Sentry | /diagnostic | /metrics | /health |
|------|---------|---------|--------|-------------|----------|---------|
| Standalone | ✅ | ✅ (لو RPC مُفَعَّل) [يحتاج تحقق — هل standalone يَكتُب RPC log؟] | opt-in | in-process | in-process [يحتاج تحقق — هل standalone يُعَرِّض /metrics endpoint؟] | in-process |
| Server | ✅ | ✅ | opt-in | in-process + HTTP | HTTP (auth) | HTTP (auth) |
| Client | ✅ | minimal [قُرئ جزئياً] | opt-in | HTTP via api_client.get_diagnostic | لا يُعَرِّض | client probes server |

## 7. Boot Flow Position (من main.py)

من قراءة فعلية لـ main.py:2325-2474:

```
main() boot sequence:
  step 0: _acquire_single_instance_lock()       (main.py:2329)
  step 0.5: atexit.register(_release_single_instance_lock)  (main.py:2348)
  step 1: app_logger.setup_logging()            (main.py:2366)
          → LoggingSetupError → MessageBoxW + sys.exit(1)  (main.py:2367-2400)
  step 1: logger.info('=== Application starting ===')  (main.py:2401)
  step 1.0a: DIAG-HTTPS tracer install          (main.py:2410-2430)
  step 1.0: _EARLY_INSTALL_OUTCOME log         (main.py:2442-2466)
  step 1.1: _maybe_initialize_sentry()         (main.py:2473)
            + _log_sentry_init_outcome(phase='startup')
  step 1.x: helpers.ensure_dirs()              (main.py:2502)
            → DataDirectoryError → MessageBoxW + sys.exit(1)
  step 1.2: QApplication                        (main.py:2566)
  step ?: SHOW-SPY tracer (env-gated)          (main.py:2574)
  ...
  step 15: signal handlers + signal-bridge timer (main.py:2943-2971)
  step ?: main-level _global_excepthook install (main.py:2991)
  step 16: logger.info('=== Application ready ===')  (main.py:2993)
          + qt_app.exec()
  shutdown: logger.info('=== Application exited ===')  (main.py:2997)
```

**ملاحظة**: الـ "module-level" `_global_exception_handler` (main.py:551-568) يُسَجَّل في import time قَبل main() — قَبل setup_logging — لِذَلِك إن كَتَب لـ logger، الـ logger قد يَكون بدون handlers بَعد (يَسقط للـ default Python configuration).

## 8. Shutdown Flow Position

من قراءة main.py:2997-3006:

```
qt_app.exec() returns
  → logger.info('=== Application exited ===')
  → cleanup show-signal file
  → _release_single_instance_lock()
  → sys.exit(exit_code)
```

atexit callback (registered step 0.5):
- `_release_single_instance_lock` (idempotent، MAIN-13).

[يحتاج تحقق — هل sentry_sdk auto-flushes via own atexit hook؟ لم أتَحَقَّق من sentry_sdk SDK behavior].

## 9. Logging-owned Markers (من قراءة فعلية)

| Marker | المَوضوع | Source |
|--------|----------|--------|
| F-002 / F-003 unification | fail-loud setup_logging | utils/logger.py:65-101 + tests pin |
| F-008 (logger context) | mkdir moved من module-level إلى setup_logging | utils/logger.py:29-31 |
| MAIN-12 | own sentinel `_logger_initialized` | utils/logger.py:55-62، 272، 391-394 |
| LOG-01 | rollover cooldown 10s + emergency 3× override | utils/logger.py:160-174، 184-247 |
| Batch 08 / Snake.md 7.17 | retry rotation handler | utils/logger.py:140-247 |
| Batch 08 / Snake.md 7.18 | setup_lock | utils/logger.py:46-53، 263 |
| R2-6 | rpc.log channel separation | utils/logger.py:27، 326-353 |
| R6-14 | threadName في format | utils/logger.py:37-39 |
| F-008 (sentry context) | per-install salt في local_settings | sentry_setup.py:155، 158-226 |
| F-008 (diagnostic context) | redact_text exposed (2026-04-24) | utils/diagnostic.py:89-111 |
| MAIN-13 (Sentry threads context) | scrub event['threads'] frame.vars | sentry_setup.py:99-111 |
| Batch 05 / Snake.md 7.14 | free-text scrubber + include_local_variables=False | sentry_setup.py:48-61، 270-291 |
| Batch 05 / Snake.md 7.15 | defensive _scrub_event wrapper | sentry_setup.py:120-146 |
| Batch 05 / Snake.md 7.19 | path redaction map | utils/diagnostic.py:26-86 |
| R7-5 | diagnostic payload structure | sentry/diagnostic + rpc_app:1351 |
| F-01 R3 | SHOW-SPY env-gating + audit script | main.py:2570-2594 + scripts/audit_temporary_diagnostics.py |
| Patch 1 (#23) | Sentry introduction | sentry_setup.py header + main.py:2973 |
| Patch 1 (#24) | DR drill introduction | scripts/dr_drill.py header |
| Batch 07 / Snake.md 6.7 | scheduler Sentry forwarding | scheduler.py:86-103 |
| Batch 08 / Snake.md 7.12 | DR drill WAL/SHM siblings + checkpoint | scripts/dr_drill.py:153-191 |
| Batch 08 / Snake.md 7.13 | DR drill stream copy | scripts/dr_drill.py:138-144 |
| DIAG-HTTPS-2026-04-20 | non-loopback HTTP tracer | api_client.py:351-401 + main.py:2403-2430 |

## 10. Markers مَلموسَة من Logging لكن مَمكوكَة في طبقات أخرى

| Marker | المَوضوع | المالك |
|--------|----------|--------|
| F-044 (correct.md #11) | atomic init_error read | Communication (rpc_app.py:58، 235-238) |
| SRV-04 | metrics lock-pair snapshot | Communication (rpc_app.py:1457-1473) |
| F-001 (audit fix، follow-up to SRV-04) | _persisted_seq invariant | Communication (rpc_app.py:2778-2800) |
| error.md #31 | metrics endpoint introduction | Communication (rpc_app.py:1423) |
| F-010 | auth on /health | Communication (rpc_app.py:1574-1581) |
| F-11 | version negotiation | Communication (rpc_app.py:1576) |
| R6-13 | DB init error visibility (set_init_error) | Database / Communication (set من launcher، read في rpc_app:1583-1592) |
| MAIN-13 (lifecycle context) | atexit safety net | Lifecycle (main.py:2347-2348) |
| F-018 | signal-bridge timer | Lifecycle (main.py:2962-2971) |
| R2-9 | belt-and-suspenders ContextVars | Communication (rpc_app.py:1908-1919، history_db.py:25-30) |
| R4-8 | history_log.ip_address column + current_ip | Database (history_db.py + tests) |
| F-07 | history cleanup skip alert | Database (history_db.py:617-671) |
| BUG-06 | atomic latch _alert_shown | Database (history_db.py:203-235) |
| H-06 | reset _alert_shown على success | Database (history_db.py:186-191) |
| F-15 | retry latch rollback على publish failure | Database (history_db.py:230-235) |
| F-13 | _change_log monotonic_ts invariant | Communication (rpc_app.py:2680-2706) |

## 11. ما يَجِب أن يَنتَقِل سلوكياً

1. fail-loud startup invariant.
2. "at least one observable handler" invariant.
3. RPC channel separation (propagate=False).
4. PII scrub multi-layer.
5. per-install salt (256-bit، per-machine).
6. path redaction (longest-first، case-insensitive، idempotent).
7. atomic init_error snapshot.
8. opt-in design (Sentry + SHOW-SPY).
9. defensive scrubber wrapper.
10. retry rotation + cooldown + emergency override.

## 12. ما لا يَنتَقِل بشَكله الحالي (مَرَشَّحات للحَسم في future/)

- Module-level globals في sentry_setup (`_enabled`، `_release`).
- Module-level sentinel `_logger_initialized`.
- Module-level cooldown state في `_RetryRotatingFileHandler`.
- 2-stage excepthook chain (module-level + main-level) في main.py.
- _build_diagnostic_payload في rpc_app.py (Communication file).
- _build_metrics_text في rpc_app.py.
- /health في rpc_app.py.
- SHOW-SPY + DIAG-HTTPS tracers في main.py.
- env-driven flags (`RPC_LOG_LEVEL`، `TRADEM_SHOW_SPY`، `TRADEM_SENTRY_SALT`، `TRADEM_ENV`).
- Duplicate diagnostic assembly (rpc_app + settings_window).
- DR drill يَستَخدِم `logging.basicConfig` بَدَلاً من utils.logger.
- Direct path imports من UI/server (`from utils.logger import LOG_PATH`).

## 13. ما هو غير مَحسوم

- ownership نِهائية لـ `/diagnostic`، `/metrics`، `/health` (Logging أم Communication؟).
- ownership نِهائية لـ `history_db` (Database storage أم Logging audit purpose؟).
- شَكل observability في future (unified surface أم 4 separate concerns؟).
- شَكل runtime level toggle (env فقط أم admin endpoint؟).
- هل dr_drill يَنتَقِل إلى utils.logger أم يَبقى مع logging.basicConfig (intentional standalone behavior)؟
- KNOWN LIMITATION (sentry_setup failed→initialized partial SDK state) — هل يَدخُل scope في future؟
