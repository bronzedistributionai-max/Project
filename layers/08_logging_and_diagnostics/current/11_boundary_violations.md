# 11 — Boundary Violations + Cross-Cutting Concerns

## 1. الغرض

تَوصيف الـ violations + cross-cutting concerns + ownership confusion. الطبقة أَفقية → بِعض violations مُتَوَقَّعَة (consumers مُتَعَدِّدون)، لكن بِعضها يَكشِف ownership غامِض أو tight coupling. كل violation أَدناه مُسَتَنَد إلى قراءة فعلية مع line numbers.

## 2. تَصنيف الـ violations

| Severity | Type | Count |
|----------|------|-------|
| HIGH | Cross-layer ownership ambiguity | 4 |
| MEDIUM | Direct path/state imports | 6 |
| LOW | Duplicate concerns | 4 |
| ACCEPTED | Horizontal-layer consumption | universal |

## 3. HIGH severity violations

### 3.1 V-LCH-01 — _build_diagnostic_payload في rpc_app.py
**الانتِهاك**: structured payload concern (Logging) يَعيش في Communication file.

**Source**: rpc_app.py:1351-1413.

**Why violation**: payload شَكل = Logging ownership. transport (HTTP) = Communication ownership. اخلاطهما يُشَوِّش.

**Why pragmatic** (من قراءة comments):
- Payload يَحتاج state من server internals (`_started_at`، `current_change_seq()`، `_global_import_active`).
- نَقله إلى utils/ يَتَطَلَّب exposing internal state.
- F-08 P4 Day 1 best-effort enrichment policy mentioned في lines 1397-1401، 1409-1412.

**Future decision**: ownership نِهائية تُحسَم في future planning.

### 3.2 V-LCH-02 — /metrics + _build_metrics_text في rpc_app.py
**الانتِهاك**: observability surface (Logging concern) يَعيش في Communication file.

**Source**: rpc_app.py:1424-1570.

**Why violation**: pull-based observability ≠ business RPC. mixing endpoints يَجعَل layer ownership غامِض.

**Why pragmatic**:
- HTTP transport = Communication concern.
- 9 internal locks read مُباشَرَة (`_persist_lock`، `_changes_lock`، `_idem_lock`، `_import_sessions_lock`، `_presence_lock`، `_rate_lock`، `_token_rate_lock`).
- لا internal endpoints framework.

**Future decision**: separate observability port؟ ownership transfer؟

### 3.3 V-LCH-03 — /health في rpc_app.py
**الانتِهاك**: connectivity probe + version + init error visibility — Logging-flavored لكن في Communication file.

**Source**: rpc_app.py:1574-1592.

**Why violation**: probe surface ≠ business RPC.

**Why pragmatic**:
- HTTP transport = Communication concern.
- F-044 atomic state reads — coupled tightly مع rpc_app's state machine.

### 3.4 V-LCH-04 — history_db (audit log) ownership
**الانتِهاك**: audit data = Database storage، لكن "audit log" semantics + alert mechanism (AUDIT_LOG_FAILURE event) = Logging concern.

**Source**: history_db.py:1-13 (docstring claims "Audit Log") + 220-235 (AUDIT_LOG_FAILURE emit) + 644-663 (DB_HEALTH_DEGRADED).

**Why violation**: audit rows = case-tied business data، لكن their purpose = forensics + observability.

**Why pragmatic**: audit أحياناً = Database (storage)، أحياناً = Logging (purpose)، أحياناً = Business Logic (rules).

**Future decision**: split audit storage (Database) من audit observability (Logging)؟

## 4. MEDIUM severity violations

### 4.1 V-IMP-01 — utils.diagnostic imports server.rpc_app
**الانتِهاك**: utility module يَستورد server module.

**Source**: utils/diagnostic.py:138.
```
from server import rpc_app
return _redact_payload(rpc_app._build_diagnostic_payload())
```

**Why violation**: direction reverse من utils → server المُتَوَقَّع.

**Why pragmatic**: facade يَختار transport — يَتَطَلَّب reach into server internals. Defer-loaded داخل function body.

### 4.2 V-IMP-02 — utils.diagnostic imports modules.api_client
**الانتِهاك**: utility module imports business module.

**Source**: utils/diagnostic.py:129.
```
from modules import api_client
return _redact_payload(api_client.get_diagnostic(timeout=10))
```

**Why pragmatic**: client transport = api_client concern. Defer-loaded.

### 4.3 V-IMP-03 — server.rpc_app imports utils.logger.RPC_LOG_PATH
**الانتِهاك**: Communication file imports Logging path constant مُباشَرَة.

**Source**: rpc_app.py:1403.
```
from utils.logger import RPC_LOG_PATH
if RPC_LOG_PATH.exists():
    payload["rpc_log_size_mb"] = ...
```

**Why pragmatic**: enrichment field needs path — exposing via API لا يَستَحِق.

### 4.4 V-IMP-04 — ui/settings_window imports paths مُباشَرَة
**الانتِهاك**: UI يَعرِف absolute paths مُباشَرَة.

**Source**: settings_window.py:843-844.
```
from utils.helpers import DB_PATH, BACKUPS_DIR, BASE_DIR
from utils.logger import LOG_PATH
```

Plus settings_window.py:370.
```
from utils.logger import get_log_size_info
```

**Why pragmatic**: settings dialog يَعرِض paths للـ user — coupling مَقبول.

### 4.5 V-IMP-05 — sentry_setup imports utils.local_settings
**الانتِهاك**: Logging يَستَهلِك Configuration & Identity.

**Source**: sentry_setup.py:195.
```
from utils import local_settings
existing = local_settings.get(_SENTRY_SALT_LOCAL_SETTING_KEY)
```

**Why pragmatic**: per-install salt = privacy concern crossing both layers. local_settings = correct location لـ per-machine state.

### 4.6 V-IMP-06 — sentry_setup uses os.environ + getpass.getuser indirectly
**الانتِهاك**: privacy primitives + OS access في Logging utility.

**Source**:
- sentry_setup.py:185 (`os.environ.get('TRADEM_SENTRY_SALT', '')`).
- main.py:2295 (`os.environ.get('TRADEM_ENV', 'development')`).
- main.py:2296 (`getpass.getuser()`).

**Why pragmatic**: env override + user_identifier = privacy concern. getpass = OS-dependent.

## 5. LOW severity violations

### 5.1 V-DUP-01 — Duplicate diagnostic report assembly
- `_build_diagnostic_payload` في rpc_app.py:1351-1413 — structured JSON.
- `_on_diagnostic_report` في settings_window.py:840-984 — text report.

**Why violation**: نَفس fields (version، DB schema، backups، log path) جُمِعَت في 2 أَماكِن.

**Why pragmatic**: structured JSON ≠ human-readable text. legitimate split لكن content overlap عالي.

**Verified facts**:
- settings_window builds report manually (lines 846-910) — System، Database، Backups، Recent Log.
- Calls redact_text(report_text) (line 922).
- Saves to disk + shows in dialog (lines 928-984).
- `_build_diagnostic_payload` separately collects similar info (rpc_app.py:1351-1413).

### 5.2 V-DUP-02 — Duplicate excepthook installation
- module-level `_global_exception_handler` (main.py:551-568).
- main-level `_global_excepthook` (main.py:2976-2991).

**Why violation**: 2 hooks chained — second wraps first. Same exception logged ERROR (main) + CRITICAL (module-level).

**Why pragmatic**: module-level catches early exceptions (قَبل main()). main-level adds Sentry forwarding بَعد wiring.

### 5.3 V-DUP-03 — Duplicate path redaction surface
- `_redact_payload` في utils/diagnostic.py:82-86 (used internally by `fetch`).
- `redact_text` في utils/diagnostic.py:89-111 (public for UI).

**Why violation**: نَفس redaction map، 2 entry points.

**Why pragmatic**: payload = dict، text = string. legitimate split.

### 5.4 V-DUP-04 — DIAG-HTTPS mirrored
- `_install_http_connection_tracer` في api_client.py:351-401 — sentinel `_DIAG_HTTPS_TRACE_INSTALLED`.
- DIAG-HTTPS install في main.py:2403-2430 — sentinel `_GLOBAL_HTTP_TRACE`.

**Why violation**: نَفس concept، 2 installations مع sentinels مُختَلِفَة. كِلاهُما يُمكِن أن يَنشَط بنَفس الوَقت.

**Why pragmatic** (من قراءة comments):
- api_client tracer = client-side perspective.
- main.py tracer = process-wide perspective (covers server outgoing too).
- Both intended to be temporary diagnostic — "REMOVE this function and its call once the rogue caller is identified" (api_client.py:371).

## 6. Universal Cross-Cutting (مَقبول لطبقة أَفقية)

### 6.1 50+ files use logging.getLogger(__name__)
**Why accepted**: horizontal layer pattern.

### 6.2 logger usage في sentry_setup itself
```
logger = logging.getLogger(__name__)  (sentry_setup.py:23)
```
**Why accepted**: best-effort + try/except prevent recursion.

### 6.3 history_db emits AUDIT_LOG_FAILURE event
**Why accepted**: event_bus = cross-cutting. Ownership of event itself = غير-مَحسوم.

### 6.4 Tray subscribes to events
[يحتاج تحقق — لم أقرأ tray subscribers].

## 7. Hidden Contracts (verified from code)

### 7.1 setup_logging must run قَبل أي logger.* call
- caller ضِمن main.py boot step 1 (main.py:2366).
- لو step 1 لم يَتَم، subsequent calls go to Python's default behavior.
- Module-level `_global_exception_handler` (main.py:551-568) installed at IMPORT TIME — قَبل setup_logging — يَكتُب لـ logger الذي ربما لا يَملِك handlers.

### 7.2 sentry_setup.initialize must run قَبل _global_excepthook
- لو not initialized، capture_exception is no-op.
- main-level excepthook installed بَعد wiring (main.py:2991) لتَجَنُّب this.
- Module-level `_global_exception_handler` لا يُحاول Sentry forward (only logger.critical).

### 7.3 _init_error must be set قَبل /health probed
- launcher.py R6-13 sets على DB init failure [قُرئ جزئياً].
- /health relies on this state (rpc_app.py:1584).

### 7.4 redact_text must be called after report assembly
- settings_window manual report assembly relies on this (settings_window.py:921-922).
- Pinned by AST guard `test_settings_window_diagnostic_report_invokes_redact_text`.

### 7.5 audit script must run في CI
- script provides exit code (0/1).
- لو CI doesn't run، script useless.

### 7.6 _logger_initialized sentinel must NOT be reset randomly
- tests reset for isolation (test_logger_rpc_handler.py:36 — `app_logger._logger_initialized = False`).
- production code that reset = pattern violation.

### 7.7 propagate=False on rpc_logger
- لو changed to True، rpc.log entries leak to app.log.
- Pinned by `test_rpc_logger_does_not_propagate`.

### 7.8 SHOW-SPY env-gated DEBUG-only
- audit script enforces (`_LOGGER_BAD_PATTERNS` regex).
- لو re-promoted to WARNING، production noise.

### 7.9 _SENSITIVE_KEYS list must include new field
- لو new payload field added with PII، MUST be added to `_SENSITIVE_KEYS` (sentry_setup.py:31-37).
- Otherwise leaks via Sentry extras.

### 7.10 redaction map must include new env path
- لو new path-style env var added، MUST be added to `_build_redaction_map` (utils/diagnostic.py:35-40).
- Otherwise diagnostic leaks Windows username.

## 8. State Coupling

### 8.1 _logger_initialized ↔ _setup_lock ↔ root_logger.handlers
3 sources of truth في utils/logger.py.
- MAIN-12 chose `_logger_initialized` as authoritative.
- root_logger.handlers checked only في "at least one observable" invariant (line 379).

### 8.2 _enabled ↔ sentry_sdk SDK state
- sentry_setup module global `_enabled` (line 25).
- vs SDK internal state.
- KNOWN LIMITATION: failed→initialized transition unverified.

### 8.3 _init_error ↔ _init_error_lock
- F-044: must be read under lock for /health + /rpc consistency.

### 8.4 _change_seq ↔ _change_log
- SRV-04: must be read under both `_persist_lock` + `_changes_lock` في metrics.
- F-001 (current_change_seq): drops outer `_persist_lock` لأن `_persisted_seq` invariant introduced (rpc_app.py:2778-2800).

### 8.5 _GLOBAL_HTTP_TRACE ↔ _DIAG_HTTPS_TRACE_INSTALLED
- 2 separate sentinels لـ same concept (DIAG-HTTPS).
- Different module attachments (`urllib3.connectionpool._GLOBAL_HTTP_TRACE` vs same module's `_DIAG_HTTPS_TRACE_INSTALLED`).
- Both can be set independently.

## 9. ما يَجِب أن لا يَنتَقِل (Anti-Patterns Summary)

من قراءة فعلية:

1. **Cross-layer direct path imports** (UI → utils.logger.LOG_PATH).
2. **Module-level globals as authoritative state** (`_logger_initialized`، `_enabled`، `_release`).
3. **Duplicate excepthook chains** (module-level + main-level مع `_previous_excepthook` / `_original_excepthook` references).
4. **Diagnostic payload + metrics + health endpoints في Communication file**.
5. **Audit log alert mechanism في Database file** (history_db emits AUDIT_LOG_FAILURE).
6. **Multiple sources of truth for logger init** (`_logger_initialized` vs `root_logger.handlers`).
7. **utils → server/modules direct imports** (utils/diagnostic.py).
8. **OS env vars as authoritative configuration** (`RPC_LOG_LEVEL`، `TRADEM_SENTRY_SALT`، `TRADEM_ENV`، `TRADEM_SHOW_SPY`).
9. **Duplicate diagnostic report assembly** (rpc_app + settings_window).
10. **DIAG-HTTPS mirroring api_client tracer** (no shared abstraction).
11. **Sentry init outcome state machine في main.py** (`_SENTRY_INIT_LAST_OUTCOME` global).
12. **dr_drill يَتَجاوَز utils.logger** (يَستَخدِم logging.basicConfig).
13. **`globals()['_logger_initialized'] = True` manual** (logger.py:393).
14. **Self-exemption في audit script by filename string**.

## 10. مَلاحظات للمستقبل

### 10.1 ما يَجِب حَلّه في future (مَرَشَّحات للحَسم):
- _build_diagnostic_payload ownership (separate from rpc_app.py).
- /metrics + /health ownership (separate from rpc_app.py أم نَقل للـ Logging؟).
- history_db audit boundary (split storage vs observability).
- duplicate report assembly (single source of truth).
- _logger_initialized vs handlers list (single authoritative).
- DIAG-HTTPS mirror — هل يَنتَقِل إلى shared utility؟

### 10.2 ما يُمكِن قَبوله:
- Logging consumed by all layers (horizontal pattern).
- best-effort try/except في Sentry/Metrics/Diagnostic.
- event_bus emission for cross-cutting events.
- KNOWN LIMITATIONs documented inline.
- Defer-loading imports داخل function bodies (utils.diagnostic).

### 10.3 ما هو غير مَحسوم:
- ownership for cross-layer concerns:
  - /diagnostic (Logging أم Communication؟).
  - /metrics (Logging أم Communication؟).
  - /health (Logging أم Communication؟).
  - history_db (Database أم Logging؟).
  - DIAG-HTTPS tracer (Logging أم Lifecycle أم Communication؟).
- شَكل abstraction layer لِلـ logger consumers (factory أم direct؟).
- شَكل observability في future (unified surface أم 4 separate concerns؟).
- dr_drill: utils.logger أم basicConfig (intentional standalone)؟
