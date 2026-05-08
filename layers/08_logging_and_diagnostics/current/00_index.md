# 00 — Index — Logging and Diagnostics Layer (Current)

> **هذا الملف هو المصدر canonical لقائمة التَقارير المُعتَمَدَة.**
> أي ملف غير مَذكور هنا = غير-مُعتَمَد.

## مَلاحظة عن طبيعة الطبقة

طبقة Logging and Diagnostics = **طبقة أَفقية داعمة** (نَصّ `00_INITIAL_LAYER_MAP.md` السطر 130). لا تَقَع تحت Lifecycle ولا فوق UI. تَقطَع كل الطبقات.

## التَقارير المُعتَمَدَة

| # | اسم التَقرير | الوَصف الموجَز |
|---|--------------|----------------|
| 00 | `00_index.md` | الفهرس + ownership classification (هذا الملف) |
| 01 | `01_overview.md` | نِطاق الطبقة + 5 surfaces |
| 02 | `02_logger.md` | utils/logger.py — root logger + RotatingFileHandler + retry rotation |
| 03 | `03_sentry_setup.md` | utils/sentry_setup.py — Sentry + PII scrub + per-install salt |
| 04 | `04_diagnostic.md` | utils/diagnostic.py — facade + path redaction map |
| 05 | `05_audit_temporary_diagnostics_script.md` | scripts/audit_temporary_diagnostics.py — process-level audit gate |
| 06 | `06_dr_drill_script.md` | scripts/dr_drill.py — DR backup smoke tests |
| 07 | `07_diagnostic_metrics_health_endpoints.md` | rpc_app.py: /diagnostic + /metrics + /health (touched-by Communication) |
| 08 | `08_excepthook_and_sentry_init.md` | main.py: 2 excepthooks + Sentry init outcome state machine + DIAG-HTTPS + SHOW-SPY (touched-by Lifecycle) |
| 09 | `09_consumers.md` | inverse map — من يَستَهلِك الطبقة |
| 10 | `10_invariants_and_contracts.md` | invariants Logging-owned + cross-layer contracts |
| 11 | `11_boundary_violations.md` | violations + cross-cutting concerns |
| 12 | `12_known_issues_active.md` | KNOWN LIMITATIONs + tripwires + gaps |
| 13 | `13_known_issues_fixed.md` | historical markers (F-002، F-003، F-008، MAIN-12، MAIN-13، LOG-01، Batch 05/07/08، R2-6، R6-14، R7-5، Patch 1 #23/#24، F-01 R3، F-044، SRV-04، F-001، error.md #31، DIAG-HTTPS) |
| 14 | `14_strengths.md` | load-bearing behaviors |
| 15 | `15_weaknesses.md` | hardships |
| 16 | `16_logging_and_diagnostics_current_preservation_summary.md` | **Closure Note** |

## Ownership Classification

### 🟢 Core ownership (الطبقة تَملِكها كاملاً)

| File | Lines | المالك |
|------|-------|--------|
| `utils/logger.py` | 441 | **Logging** (Core) |
| `utils/sentry_setup.py` | 344 | **Logging** (Core) |
| `utils/diagnostic.py` | 141 | **Logging** (Core) |
| `scripts/audit_temporary_diagnostics.py` | 272 | **Logging** (Core، audit tool) |
| `scripts/dr_drill.py` | 280 | **Logging / Lifecycle مُشتَرَك** [يحتاج حسم] — DR concern + uses logging.basicConfig (لا يَستَخدِم utils.logger) |

### 🟡 Touched-by (مَلكية ثانوية أو مُشْتَرَكة)

| File | الجِزء المَعني | المالك الأَساسي | المالك الثانوي |
|------|----------------|------------------|------------------|
| `server/rpc_app.py` (3,639 سطر) | rpc_logger init (line 53)، _init_error state (lines 57-58، 223-238)، _build_diagnostic_payload (lines 1351-1413)، /diagnostic (lines 1416-1420)، _build_metrics_text (lines 1424-1552)، /metrics (lines 1555-1570)، /health (lines 1574-1592) | **Communication** | **Logging** يَستَهلِك payload + metrics + health surface |
| `main.py` (3,015 سطر) | module-level `_global_exception_handler` (lines 547-568)، `_maybe_initialize_sentry` (lines 2250-2301)، `_log_sentry_init_outcome` (lines 2304-2322)، DIAG-HTTPS (lines 2403-2430)، setup_logging fatal path (lines 2350-2400)، SHOW-SPY (lines 2570-2594)، main-level `_global_excepthook` (lines 2973-2991) | **Lifecycle** | **Logging** يَستَهلِك excepthook chain + Sentry init |
| `modules/scheduler.py` | `_capture_scheduler_exception` (lines 86-103) + استِهلاك في _run_cycle_body (line 262) + _run_auto_backup (line 382) | **Services & Jobs** | **Logging** consumer (Sentry forwarding) |
| `modules/history_db.py` (+770 سطر) | history_log audit table + AUDIT_LOG_FAILURE event (lines 220-235) + DB_HEALTH_DEGRADED على cleanup skip threshold (lines 643-663) | **Database / Business Logic** (audit data) | **Logging** [يحتاج حسم — هل audit purpose يَنقُل ownership؟] |
| `ui/settings_window.py` | `_build_log_info` (lines 369-436)، `_on_diagnostic_report` (lines 840-984) | **UI** | **Logging** consumer (LOG_PATH, get_log_size_info, redact_text) |
| `modules/api_client.py` | `_install_http_connection_tracer` (lines 351-401)، `get_diagnostic` (lines 834-844) | **Communication** (client) | **Logging** consumer (DIAG-HTTPS tracer + diagnostic transport) |

### 🔵 Tests pinning Logging invariants

| File | يُثَبِّت |
|------|---------|
| `tests/test_logger_rpc_handler.py` | R2-6 channel + R6-14 threadName + F-002/F-003 fail-loud + MAIN-12 sentinel + LoggingSetupError as RuntimeError |
| `tests/test_sentry_setup.py` | DSN no-op + scrub keys + scrub breadcrumbs + drop request body + hash deterministic + capture safe when disabled |
| `tests/test_F008_sentry_salt_per_install.py` | env var resolution + local_settings persistence + per-machine differs + None on failure + AST guard against public-literal regression |
| `tests/test_F008_diagnostic_redaction.py` | redact_text masks LOCALAPPDATA/USERPROFILE/BASE_DIR + idempotent + case-insensitive + multiline + non-string graceful + AST guard `_on_diagnostic_report` invokes redact_text |
| `tests/test_history_ip_logging.py` | history_log.ip_address column + current_ip ContextVar + log writes explicit IP + None when unset (R4-8) |

## نِقاط التَماس مع الطبقات الأخرى

### Logging ↔ Lifecycle
- `setup_logging()` يُستَدعى step 1 من main boot (main.py:2366).
- `LoggingSetupError` يَفرِض fail-loud + native MessageBoxW + sys.exit(1) (main.py:2367-2400).
- `sys.excepthook` chain — module-level (main.py:567-568) + main-level (main.py:2991).
- `_maybe_initialize_sentry()` يُستَدعى مَرَّة واحدة في main() (main.py:2473) [قُرئ جزئياً — لم أرَ استِدعاء "late re-init" في main.py الذي قَرَأته. الادعاء بأن Sentry init يَحدُث مَرَّتَين يَحتاج تحقق].

### Logging ↔ Communication
- `rpc.log` channel separated من app.log (R2-6، utils/logger.py lines 326-353).
- `/diagnostic`، `/metrics`، `/health` endpoints على HTTP server (rpc_app.py).
- `_init_error` state propagated to /health + /rpc (R6-13).
- `X-Caller-User` + IP propagated to `history_db.current_user` + `history_db.current_ip` ContextVars (R2-9، R4-8).
- `DIAG-HTTPS` tracer mirrors `api_client._install_http_connection_tracer` (api_client.py:351 + main.py:2403-2430).

### Logging ↔ Configuration & Identity
- Sentry DSN + `error_reporting_enabled` في app_config.json (sentry_setup.py + main.py:2278-2288).
- `sentry_user_salt` في local_settings.json (sentry_setup.py:155 + 195-219) — F-008 per-install salt.
- env vars: `RPC_LOG_LEVEL` (logger.py:334)، `TRADEM_SENTRY_SALT` (sentry_setup.py:185)، `TRADEM_ENV` (main.py:2295)، `TRADEM_SHOW_SPY` (main.py:2574).
- `getpass.getuser()` لـ user_identifier (main.py:2291، 2296).

### Logging ↔ Database
- `history_log` table = audit data — Database storage، Logging-flavored purpose.
- `notification_log` table مَذكور كـ table تُنَظَّف في cleanup_old_records (history_db.py:710).
- `AUDIT_LOG_FAILURE` event (history_db.py:222-229) — published من Database file، consumed من tray (UI).
- `DB_HEALTH_DEGRADED` event (history_db.py:654) — published على cleanup_skip_streak.

### Logging ↔ UI
- Settings window: log size display + diagnostic report dialog + redact_text route (settings_window.py:370، 844، 921).
- tray يَستَهلِك AUDIT_LOG_FAILURE + DB_HEALTH_DEGRADED events [يحتاج تحقق — لم أقرأ tray subscribers].

### Logging ↔ Services & Jobs
- `scheduler._capture_scheduler_exception` wrapper (scheduler.py:86-103).
- `_run_auto_backup` logging (scheduler.py:280-382).
- DR drill (`scripts/dr_drill.py`) ضِمن services concern — uses own logging.basicConfig، لا utils.logger.

## Boundary Violations الأَوَّلية (تُفَصَّل في 11_boundary_violations.md)

1. `_build_diagnostic_payload` يَعيش في rpc_app.py (Communication file) — Logging concern في transport file.
2. `_build_metrics_text` + `/metrics` endpoint نَفس النَمَط.
3. `/health` endpoint كذلك.
4. `history_db` يُصدِر AUDIT_LOG_FAILURE event — alert mechanism في Database file.
5. SHOW-SPY + DIAG-HTTPS tracers في main.py (Lifecycle file).
6. Settings window يَستورد LOG_PATH + DB_PATH + BACKUPS_DIR مُباشَرَة من utils.helpers + utils.logger.
7. `utils/diagnostic.py` يَستورد `from server import rpc_app` و `from modules import api_client` — direction reverse.
8. `scripts/dr_drill.py` يَستَخدِم `logging.basicConfig` — يَتَجاوَز utils.logger كاملاً.

## مَلاحظات تشغيلية

- **opt-in design** — Sentry + SHOW-SPY مُعَطَّلَتان افتراضياً.
- **fail-loud في startup** — LoggingSetupError = fatal.
- **best-effort في runtime** — sentry_setup + metrics + diagnostic enrichment يَستَخدِمون try/except.
- **PII scrub multi-layer** (sensitive keys + free-text + frame locals + threads + breadcrumbs).
- **path redaction multi-layer** (diagnostic payload + redact_text للـ UI manual reports).
- **Windows-specific** — `_RetryRotatingFileHandler` يَتَعامَل مع Windows file lock thrash. utils/logger.py لا يَكشِف Windows-specific behavior في APIs.
