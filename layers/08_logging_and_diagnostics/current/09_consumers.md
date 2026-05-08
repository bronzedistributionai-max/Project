# 09 — Consumers (Inverse Map: من يَستَهلِك Logging and Diagnostics)

## 1. الغرض

تَوصيف من يَستَهلِك الطبقة + كيف. الطبقة أَفقية → consumers مُتَعَدِّدون عبر كل الطبقات.

## 2. الـ Consumer Patterns

### 2.1 Pattern 1: `logging.getLogger(__name__)` consumers
كل ملف Python في المشروع تقريباً. **direct consumer of root logger**.

من grep counts (احصاء فعلي):
- `main.py`: 20 occurrences.
- `modules/`: 14 ملف يَستَخدِم `logging.getLogger`.
- `utils/`: 13 ملف.
- `ui/`: لا يَتَوَفَّر count دَقيق [يحتاج تحقق].
- `server/`: rpc_app.py uses both `logger` و `rpc_logger` (lines 52-53).
- `scripts/`: dr_drill.py + audit_temporary_diagnostics.py (own setups).

### 2.2 Pattern 2: 'rpc' channel consumers
Logger name = `'rpc'`:
- `server/rpc_app.py:53` — rpc_logger init.
- `modules/api_client.py` [يحتاج تحقق — لم أَرَ rpc logger usage في الـ slices التي قَرَأتها].

### 2.3 Pattern 3: Sentry consumers (verified)
- `main.py:_global_excepthook` (lines 2978-2989) — Sentry forward من uncaught exceptions.
- `main.py:_maybe_initialize_sentry` (lines 2250-2301) — config + init.
- `modules/scheduler.py:_capture_scheduler_exception` (lines 86-103) — Sentry forward من scheduler jobs.

### 2.4 Pattern 4: Diagnostic consumers (verified)
- `ui/settings_window.py:_on_diagnostic_report` (lines 840-984) — manual report assembly + redact_text.
- HTTP `/diagnostic` endpoint (rpc_app.py:1416-1420) — auth-required external probe.
- `utils.diagnostic.fetch()` (utils/diagnostic.py:114-141) — facade unified for all modes.

### 2.5 Pattern 5: Health + Metrics consumers
- HTTP `/health` (auth-required external probe).
- HTTP `/metrics` (auth-required external scraper).
- `modules/api_client` — client-mode boot probes [يحتاج تحقق — لم أَقرأ api_client.health()].
- `/rpc` internal check (rpc_app.py:1626-1635 — R6-13).

## 3. Detailed Consumer Map (verified from code reading)

### 3.1 main.py (Lifecycle entry point)

من قراءة فعلية، direct usage:
- `import logging` + `logger = logging.getLogger(__name__)` (line 548).
- `app_logger.setup_logging()` boot step 1 (line 2366).
- `app_logger.LoggingSetupError` fatal handler (line 2367).
- `sys.excepthook` chain — module-level (line 568) + main-level (line 2991).
- `_maybe_initialize_sentry()` boot step (line 2473).
- `_log_sentry_init_outcome` (line 2474).
- `sentry_setup.capture_exception` (line 2986).
- DIAG-HTTPS tracer (lines 2403-2430).
- SHOW-SPY tracer (lines 2570-2594).
- `logger.info('=== Application starting ===')` (line 2401).
- `logger.info('=== Application ready ===')` (line 2993).
- `logger.info('=== Application exited ===')` (line 2997).
- 20+ `logger.*` calls overall (per grep count).

### 3.2 server/rpc_app.py (Communication)

من قراءة فعلية:
- `import logging` + `logger = logging.getLogger(__name__)` (line 52).
- `rpc_logger = logging.getLogger("rpc")` (line 53).
- `_init_error` state + `_init_error_lock` (lines 57-58).
- `set_init_error()` (lines 223-232) + `_get_init_error()` (lines 235-238) — F-044.
- `_build_diagnostic_payload()` (lines 1351-1413) — R7-5.
- `_build_metrics_text()` (lines 1424-1552) — error.md #31 + SRV-04.
- `/diagnostic`، `/metrics`، `/health` endpoints (lines 1416-1592).
- imports `RPC_LOG_PATH` from utils.logger (line 1403).
- imports `BACKUPS_DIR` from utils.helpers (line 1381).
- rpc_logger usage (verified):
  - line 1737: idempotency hit (INFO).
  - lines 1798-1801: slow rpc warning.
  - lines 1830-1836: rpc error warning + correlation id + exc_info.
  - lines 1848-1851: safe exception debug.
- logger usage (verified):
  - lines 111، 119، 126: configure() warnings (malformed token entries).
  - line 158: configure() info.
  - lines 169، 176، 182: configure() warnings.
  - lines 1979-1983: paginated limit clamp warning.
  - lines 2697-2705: F-13 invariant warning (missing monotonic_ts).
  - lines 2718-2722: change_persist_dedup INFO threshold.
  - lines 2746-2750: record_change persist failed ERROR.
  - lines 2771-2774: change_persist threshold INFO.

### 3.3 server/launcher.py (Lifecycle / Communication)

من قراءة محدودة [قُرئ جزئياً — لم أقرأ launcher.py في هذه الجلسة]:
- يَستَخدِم logging.getLogger.
- يَستَدعي `set_init_error` (R6-13).
- LCH-03 release failure WARNING [يحتاج تحقق — لم أَرَ الـ implementation].

### 3.4 modules/scheduler.py (Services)

من قراءة فعلية للـ slice:
- `logger = logging.getLogger(__name__)` (line 45).
- `_capture_scheduler_exception(exc, *, job)` (lines 86-103) — Batch 07 / Snake.md 6.7.
  - import sentry_setup داخل function (defensive).
  - `sentry_setup.capture_exception(exc, job=job)`.
  - try/except — Sentry must never crash us.
- استخدام في `_run_cycle_body` (line 262):
  ```
  except Exception as exc:
      logger.error('run_protected_cycle: cycle failed: %s', exc, exc_info=True)
      _capture_scheduler_exception(exc, job=_JOB_ID)
  ```
- استخدام في `_run_auto_backup` (line 382):
  ```
  except Exception as exc:
      logger.error('_run_auto_backup: failed: %s', exc, exc_info=True)
      _capture_scheduler_exception(exc, job=_AUTO_BACKUP_JOB_ID)
  ```
- 30+ `logger.*` calls عَبر الـ scheduler [قُرئ جزئياً — لم أقرأ كامل scheduler.py].

### 3.5 modules/api_client.py (Communication client)

من قراءة فعلية للـ slice:
- `logger = logging.getLogger(__name__)` [قُرئ جزئياً — لم أَرَ الـ init line بشكل صَريح في الـ slices].
- `_install_http_connection_tracer` (lines 351-401) — DIAG-HTTPS-2026-04-20.
  - يُثَبِّت `_DIAG_HTTPS_TRACE_INSTALLED` sentinel على urllib3.connectionpool.
  - logs ERROR على non-loopback HTTP attempts.
  - يُستَدعى من `configure()` (line 348).
- `get_diagnostic(timeout=10.0)` (lines 834-844) — F-002 audit fix + F-18.
  - HTTP GET `{base}/diagnostic`.
  - returns dict أو error.

### 3.6 modules/database.py (Database)

من grep count: 2 occurrences. لم أقرأ الـ slices [يحتاج تحقق].

### 3.7 modules/cases_db.py + history_db.py + settings_db.py + status_db.py + others (Database)

من grep counts: 1 each (10+ files).
- **history_db.py**: قُرئت slices.
  - `logger = logging.getLogger(__name__)` (line 34).
  - `current_user`, `current_ip` ContextVars (lines 25-30) — R2-9 + R4-8.
  - `_consecutive_failures` + `_FAILURE_ALERT_THRESHOLD = 3` (lines 39-41).
  - `_consecutive_cleanup_skips` + `_CLEANUP_SKIP_ALERT_THRESHOLD = 3` (lines 51-53).
  - `log()` function (lines 66-235) — DB-03 transactional + AUDIT_LOG_FAILURE event (BUG-06 atomic latch).
  - `cleanup_old_records()` (lines 580-770) — DB_HEALTH_DEGRADED escalation (F-07 follow-up).

### 3.8 ui/settings_window.py (UI)

من قراءة فعلية للـ slices:
- `from utils.logger import get_log_size_info` (line 370) — في `_build_log_info`.
- `from utils.logger import LOG_PATH` (line 844) — في `_on_diagnostic_report`.
- `from utils.diagnostic import redact_text` (line 921) — F-008 routing.
- `from utils.helpers import DB_PATH, BACKUPS_DIR, BASE_DIR` (line 843).
- Diagnostic Report button (line 473-477).
- `_build_log_info` (lines 369-436) — usage display + threshold colors (70%/90%).
- `_on_diagnostic_report` (lines 840-984):
  - manual report assembly with `lines.append(...)`.
  - System info (OS، Python، Frozen، Base Dir).
  - Database info (Path، Schema، Journal، Integrity، Cases، FTS).
  - Backups info.
  - Recent log tail (last 50 lines).
  - `redact_text(report_text)` — F-008.
  - Save to `DATA_DIR / f'diagnostic_report_{utc_filename_stamp()}.txt'`.
  - QDialog with QTextEdit + copy-to-clipboard button.

### 3.9 ui/redesign + others (UI)

من grep [قُرئ جزئياً — لم أقرأ ui/redesign في هذه الجلسة].

### 3.10 utils/* (cross-cutting)

من قراءة فعلية لـ utils/sentry_setup.py:
- `logger = logging.getLogger(__name__)` (line 23).
- يَستَخدِم logger.warning في multiple paths (best-effort).

من قراءة فعلية لـ utils/diagnostic.py:
- لا يَستَخدِم logger مُباشَرَة [قُرئ كاملاً].

من grep counts، 13 ملف utils يَستَخدِم `logging.getLogger`.

### 3.11 scripts/* (Lifecycle/Database)

- **scripts/audit_temporary_diagnostics.py**: لا يَستَخدِم logger [قُرئ كاملاً].
- **scripts/dr_drill.py**: `logging.basicConfig` خاص (lines 44-47) + `logger = logging.getLogger('dr_drill')` (line 48).
- diagnose_*.py (6 ملف): [قُرئ جزئياً — لم أقرأهم تَفصيلاً].
- cleanup_orphan_columns.py، repair_column_meta_scope.py، probe_scenarios.py: [قُرئ جزئياً].

### 3.12 tests/* (Testing)

من قراءة فعلية لـ tests:
- `test_logger_rpc_handler.py` (224 سطر، قُرئ كاملاً).
- `test_sentry_setup.py` (89 سطر، قُرئ كاملاً).
- `test_F008_sentry_salt_per_install.py` (177 سطر، قُرئ كاملاً).
- `test_F008_diagnostic_redaction.py` (188 سطر، قُرئ كاملاً).
- `test_history_ip_logging.py` (63 سطر، قُرئ كاملاً).
- `test_main_role_branching.py` (sentry init outcome) [قُرئ جزئياً — لم أقرأ هذا الـ test].
- `test_batch05_server_security.py` (broader scrub) [قُرئ جزئياً].

## 4. Reverse: من يَستَهلِك ماذا

### 4.1 utils/logger.py = consumed by ALL Python files
عَملياً كل ملف Python في المشروع يَستَدعي `logging.getLogger`.

### 4.2 utils/sentry_setup.py
- `main.py:_global_excepthook` (line 2986).
- `main.py:_maybe_initialize_sentry` (line 2265).
- `modules/scheduler.py:_capture_scheduler_exception` (lines 97-99).
- (indirect via excepthook chain + scheduler wrapper).

### 4.3 utils/diagnostic.py
- `ui/settings_window.py:_on_diagnostic_report` (line 921 — `from utils.diagnostic import redact_text`).
- (in-process by /diagnostic endpoint via _build_diagnostic_payload — but redaction happens in caller).
- (HTTP by client mode via api_client.get_diagnostic — caller still calls _redact_payload).

### 4.4 _build_diagnostic_payload (rpc_app.py:1351)
- `/diagnostic` endpoint (line 1420).
- `utils.diagnostic.fetch()` (line 139 — `from server import rpc_app; rpc_app._build_diagnostic_payload()`).

### 4.5 _build_metrics_text (rpc_app.py:1424)
- `/metrics` endpoint only (line 1568).
- لا internal consumers — pull-only.

### 4.6 _get_init_error / set_init_error (rpc_app.py)
- `/health` endpoint reads (line 1584).
- `/rpc` endpoint reads (line 1626).
- `server/launcher.py` sets [يحتاج تحقق — لم أتَحَقَّق من تَفاصيل launcher.py في هذه الجلسة].

### 4.7 history_db.log (Database/Audit)
- callers في كل write path: cases_db، settings_db، إلخ [قُرئ جزئياً].

## 5. Cross-Layer Consumer Boundaries (verified)

### 5.1 Logging يُستَهلَك عبر كل الطبقات
هذا **expected** للطبقة الأفقية. لا violation — هو السلوك المَطلوب.

### 5.2 Logging يَستَهلِك من utils.helpers
`from utils.helpers import BASE_DIR` (logger.py:22، diagnostic.py:31).

### 5.3 Logging يَستَهلِك من utils.local_settings
`from utils import local_settings` (sentry_setup.py:195) — per-install salt.

### 5.4 Logging يَستَهلِك من utils.app_config (indirect via main.py)
DSN + error_reporting flag (main.py:2278-2288).

### 5.5 utils/diagnostic.py يَستَهلِك من server + modules
- `from server import rpc_app` (line 138).
- `from modules import api_client` (line 129).

### 5.6 Settings UI يَستَهلِك paths مُباشَرَة من utils.logger
`from utils.logger import LOG_PATH` (settings_window.py:844)، `from utils.logger import get_log_size_info` (settings_window.py:370).

## 6. Observability via event_bus (Cross-cutting)

### 6.1 AUDIT_LOG_FAILURE
- Source: `history_db.log()` (history_db.py:222-229).
- Threshold: `_FAILURE_ALERT_THRESHOLD = 3` consecutive failures.
- Atomic latch via `_alert_shown` (BUG-06).
- Consumer: tray balloon [يحتاج تحقق — لم أقرأ tray subscribers].

### 6.2 DB_HEALTH_DEGRADED
- Source: `history_db.cleanup_old_records()` (history_db.py:654) — cleanup_skip_streak.
- Threshold: `_CLEANUP_SKIP_ALERT_THRESHOLD = 3`.
- Source: `database` (general) [يحتاج تحقق].
- Consumer: tray balloon + monitoring stream [يحتاج تحقق].

### 6.3 Sentry forwarding (out-of-band)
- Source 1: `main.py:_global_excepthook` (line 2986).
- Source 2: `modules/scheduler.py:_capture_scheduler_exception` (line 99).
- Consumer: external Sentry server (لو enabled).

## 7. ما يَجِب أن لا يَكسِر التَطبيق

### 7.1 Logger crash لا يَكسِر التَطبيق (post-setup)
**Caveat**: setup_logging يُمكِن أن يَفشَل fatally (LoggingSetupError) في startup فقط (logger.py:283-294, 379-387).

After setup:
- `_RetryRotatingFileHandler.doRollover` failure → cooldown + stderr (logger.py:237-246).
- File handler creation failure → stderr fallback (logger.py:319-324).
- RPC handler creation failure → stderr fallback (logger.py:350-353).

### 7.2 Sentry crash لا يَكسِر التَطبيق
**Caveat**: try/except حول كل sentry_sdk call (sentry_setup.py:341-344، main.py:2987-2988، scheduler.py:100-103).

### 7.3 Diagnostic crash لا يَكسِر التَطبيق
**Caveat**: 
- `_build_diagnostic_payload` best-effort enrichment (rpc_app.py:1378-1379، 1396-1401، 1408-1412).
- `fetch()` returns `{"error": ...}` (utils/diagnostic.py:132-134، 140-141).

### 7.4 Metrics crash لا يَكسِر التَطبيق
**Caveat**: try/pass حول disk metric (rpc_app.py:1547-1548). Lock acquires can theoretically deadlock — لكن locks well-known.

### 7.5 Health crash لا يَكسِر التَطبيق
**Caveat**: simple endpoint، لا exceptions مُتَوَقَّعَة من قراءة الكود.

### 7.6 audit script crash لا يَكسِر CI
**Caveat**: exit code 1 على failure — CI does break (intentional).

### 7.7 dr_drill crash لا يَكسِر التَطبيق
**Caveat**: standalone script — لا runtime impact.

## 8. مَلاحظات للمستقبل

### 8.1 ما يَنتَقِل سلوكياً
- horizontal layer model.
- universal `logging.getLogger(__name__)` consumer pattern.
- defensive Sentry forwarding (try/except).
- best-effort diagnostic enrichment.
- best-effort metrics gauges.
- event_bus emission for AUDIT_LOG_FAILURE + DB_HEALTH_DEGRADED.
- separation of pull (HTTP endpoints) vs push (excepthook + scheduler wrapper).
- Sentry forward من 2 sources (main excepthook + scheduler).

### 8.2 ما لا يَنتَقِل بشَكله الحالي

- direct cross-layer imports (utils → server، utils → modules، ui → utils paths).
- `from utils.logger import LOG_PATH` UI dependency.
- duplicate report assembly (rpc_app `_build_diagnostic_payload` + settings_window `_on_diagnostic_report`).
- direct event_bus emission من Database file (history_db).
- module-level logger naming (`logging.getLogger(__name__)`) ubiquitous.
- DIAG-HTTPS mirrored بين main.py + api_client.py (duplicate concern).

### 8.3 ما هو غير مَحسوم

- هل كل ملف يَبقى consumer مُباشِر، أم يَمُرّ عبر abstraction (logger factory)؟
- شَكل event_bus emission (Logging أم Database أم cross-cutting؟).
- هل observability يُوَحَّد (Sentry + metrics + diagnostic + audit + tracers في single surface)؟
- هل الطبقة تَبقى أَفقية، أم تُجَزَّأ (logger=cross-cutting، diagnostic=API، metrics=ops، sentry=external)؟
- هل tray subscribers لـ AUDIT_LOG_FAILURE + DB_HEALTH_DEGRADED مُحَدَّدون فعلاً [يحتاج تحقق].
