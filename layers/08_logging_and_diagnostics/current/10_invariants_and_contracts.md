# 10 — Invariants + Cross-Layer Contracts

## 1. الغرض

تَوصيف الـ invariants (لا قابلة للتَفاوض) + cross-layer contracts (ما يَملِك من ماذا) من قراءة فعلية للكود.

## 2. Logger Invariants (Logging-owned، utils/logger.py)

### 2.1 LOG-INV-01 — setup_logging idempotent
**Source**: utils/logger.py:268-273 (MAIN-12 sentinel).
```
if _logger_initialized:
    return
```
Latched at END (lines 391-394).

### 2.2 LOG-INV-02 — setup_logging thread-safe
**Source**: utils/logger.py:263 (Batch 08 / Snake.md 7.18).
```
with _setup_lock:
    _setup_logging_locked(level)
```

### 2.3 LOG-INV-03 — Fail-loud startup
**Source**: utils/logger.py:283-294 (logs_dir) + 379-387 (no_handlers).
```
LOGS_DIR creation failure → LoggingSetupError(kind='logs_dir')
no observable handlers       → LoggingSetupError(kind='no_handlers')
```
Pinned by 2 tests في test_logger_rpc_handler.py.

### 2.4 LOG-INV-04 — At-least-one-observable
**Source**: utils/logger.py:379-387.
```
if not root_logger.handlers:
    raise LoggingSetupError(kind='no_handlers', ...)
```
**ملاحظة**: check يَفحَص root_logger.handlers فقط — rpc_logger NOT counted (lines 376-378 docstring).

### 2.5 LOG-INV-05 — Sentinel latched at END
**Source**: utils/logger.py:391-394.
```
_logger_initialized = True                   # local
globals()['_logger_initialized'] = True      # module-level
```
mid-init exception → sentinel stays False → next call retries.

### 2.6 LOG-INV-06 — RPC channel propagate=False
**Source**: utils/logger.py:349.
```
rpc_logger.propagate = False
```
Pinned by `test_rpc_logger_does_not_propagate` (test_logger_rpc_handler.py:57-69).

### 2.7 LOG-INV-07 — UTF-8 encoding
**Source**: utils/logger.py:314، 341.
```
encoding='utf-8'
```

### 2.8 LOG-INV-08 — PIL silenced to WARNING
**Source**: utils/logger.py:301.
```
logging.getLogger('PIL').setLevel(logging.WARNING)
```

### 2.9 LOG-INV-09 — Side-effect-free import
**Source**: utils/logger.py:29-31 (comment) + line 284 (mkdir inside setup_logging).
import utils.logger لا يُنشِئ directory.

### 2.10 LOG-INV-10 — Rotation resilience
**Source**: utils/logger.py:140-247 (Batch 08 / Snake.md 7.17 + LOG-01).
- 5 retries × 100ms backoff.
- 10s cooldown بَعد exhausted retries.
- 3× emergency override.

### 2.11 LOG-INV-11 — LoggingSetupError NOT OSError
**Source**: utils/logger.py:103.
```
class LoggingSetupError(RuntimeError):
```
Pinned by `test_logging_setup_error_is_runtime_not_os_error` (test_logger_rpc_handler.py:213-223).

## 3. Sentry Invariants (Logging-owned، utils/sentry_setup.py)

### 3.1 SENT-INV-01 — Opt-in (DSN required)
**Source**: utils/sentry_setup.py:254-256.
```
if not dsn:
    logger.info('sentry_setup: DSN empty — error reporting disabled')
    return
```
Pinned by `test_initialize_empty_dsn_is_noop`.

### 3.2 SENT-INV-02 — Multi-layer PII scrub
**Source**: utils/sentry_setup.py:64-117 (`_scrub_event_core`).
- 6 layers: request body + extra + breadcrumb data + breadcrumb message + exception value + exception/threads frame.vars + logentry message.
- Pinned by 3 tests في test_sentry_setup.py.

### 3.3 SENT-INV-03 — include_local_variables=False
**Source**: utils/sentry_setup.py:291.
```
sentry_sdk.init(**_init_kwargs, include_local_variables=False)
```
Fallback لـ older SDK (lines 292-298).

### 3.4 SENT-INV-04 — Defensive scrubber
**Source**: utils/sentry_setup.py:120-146.
scrubber crash → minimal placeholder بَدَلاً من event drop (Batch 05 / Snake.md 7.15).

### 3.5 SENT-INV-05 — Per-install salt (256-bit)
**Source**: utils/sentry_setup.py:202-203.
```
import secrets
new_salt = secrets.token_hex(32)
```
F-008 audit fix. Pinned by `test_F008_resolve_user_salt_generates_persistent_per_install_value` + AST guard `test_F008_no_public_literal_salt_path_remains`.

### 3.6 SENT-INV-06 — Skip set_user على salt failure
**Source**: utils/sentry_setup.py:236-239 (`_hash_user`) + 311-318 (`initialize`).
```
salt = _resolve_user_salt()
if salt is None:
    return None
```
caller MUST treat None as "skip set_user". Pinned by `test_F008_hash_user_returns_none_when_no_salt_available`.

### 3.7 SENT-INV-07 — capture_exception never crashes
**Source**: utils/sentry_setup.py:336-344.
```
def capture_exception(exc, **context):
    if not _enabled:
        return
    try:
        ...
    except Exception as scope_exc:
        logger.warning(...)
```
Pinned by `test_capture_exception_when_disabled_is_silent`.

### 3.8 SENT-INV-08 — KeyboardInterrupt re-raised (excepthook)
**Source**: main.py:558-560 (module-level) + main.py:2979-2981 (main-level).
```
if issubclass(exc_type, KeyboardInterrupt):
    sys.__excepthook__(exc_type, exc_value, exc_tb)  # or _original_excepthook
    return
```

### 3.9 SENT-INV-09 — Free-text regex bound 256 chars
**Source**: utils/sentry_setup.py:50-52.
```
_QUOTED_PAYLOAD_PATTERN = _re.compile(
    r"""(['"])([^'"\n]{0,256})\1"""
)
```

### 3.10 SENT-INV-10 — KNOWN LIMITATION inline
**Source**: utils/sentry_setup.py:155-183 (docstring) + main.py:2304-2322 (`_log_sentry_init_outcome`).
failed→initialized transition surfaced WARNING + tripwire instructions.

## 4. Diagnostic Invariants (Logging-owned، utils/diagnostic.py)

### 4.1 DIAG-INV-01 — Transport-agnostic payload
**Source**: utils/diagnostic.py:114-141 (`fetch()`).
```
if role == "client":
    return _redact_payload(api_client.get_diagnostic(timeout=10))
return _redact_payload(rpc_app._build_diagnostic_payload())
```

### 4.2 DIAG-INV-02 — Path redaction
**Source**: utils/diagnostic.py:26-86.
- BASE_DIR + LOCALAPPDATA + APPDATA + USERPROFILE + HOME → tokens.
- Sorted longest-first (line 49).
- Case-insensitive (lines 64-71).
- Idempotent (tests pin).

### 4.3 DIAG-INV-03 — redact_text exposed for UI
**Source**: utils/diagnostic.py:89-111.
F-008 (2026-04-24). Pinned by `test_settings_window_diagnostic_report_invokes_redact_text` (AST guard).

### 4.4 DIAG-INV-04 — Best-effort enrichment
**Source**: utils/diagnostic.py:128-141 (try/except).
```
try:
    return _redact_payload(api_client.get_diagnostic(timeout=10))
except Exception as exc:
    return {"error": f"{type(exc).__name__}: {exc}"}
```

### 4.5 DIAG-INV-05 — No business data في payload
**Source**: rpc_app.py:1351-1413 — payload schema only contains version/uptime/system_time/change_seq/import_in_progress/schema_version/journal_mode/quick_check/case_count/db_error/last_backup_at/last_backup_size_mb/rpc_log_size_mb.

### 4.6 DIAG-INV-06 — Recursive walking
**Source**: utils/diagnostic.py:53-79 — dict/list/tuple recursive.

### 4.7 DIAG-INV-07 — Non-string preserved
**Source**: utils/diagnostic.py:79، 106-107.
Pinned by `test_redact_text_accepts_non_string_gracefully`.

### 4.8 DIAG-INV-08 — Idempotent redact
**Source**: tokens like `{BASE_DIR}` لا تَتَطابَق مع env vars الفِعليَّة.
Pinned by `test_redact_text_is_idempotent`.

## 5. Metrics Invariants (Logging-owned via shared rpc_app file)

### 5.1 METR-INV-01 — Lock-pair atomic snapshot (SRV-04)
**Source**: rpc_app.py:1470-1473.
```
with _persist_lock:
    with _changes_lock:
        seq_now = _change_seq
        log_size = len(_change_log)
```

### 5.2 METR-INV-02 — No new counters
**Source**: rpc_app.py:1429-1431 (docstring).
```
... small, load-bearing set of gauges derived from existing in-memory
state: no new counters to instrument, no new locks.
```

### 5.3 METR-INV-03 — Best-effort enrichment
**Source**: rpc_app.py:1547-1548.
```
except Exception:
    pass  # metrics endpoint never breaks on best-effort probes
```

### 5.4 METR-INV-04 — OpenMetrics-compatible format
**Source**: rpc_app.py:1438-1444 + 1550-1552.
```
def _gauge(name, value, help_text):
    lines.append(f"# HELP {name} {help_text}")
    lines.append(f"# TYPE {name} gauge")
    lines.append(f"{name} {value}")
...
lines.append("")
return "\n".join(lines)
```

### 5.5 METR-INV-05 — Auth-gated
**Source**: rpc_app.py:1565.
```
_check_auth(authorization)
```

## 6. Health Invariants (shared rpc_app file)

### 6.1 HEALTH-INV-01 — Atomic init_error read (F-044)
**Source**: rpc_app.py:235-238 (`_get_init_error`) + 1584 (used by /health).
```
with _init_error_lock:
    return _init_error
```

### 6.2 HEALTH-INV-02 — Init error propagated to /rpc
**Source**: rpc_app.py:1626-1635.
```
init_err = _get_init_error()
if init_err is not None:
    return JSONResponse(
        status_code=503,
        content={"error": rpc_types.encode_exception(
            RuntimeError(f"Server not ready: {init_err}")
        )},
    )
```

### 6.3 HEALTH-INV-03 — Auth-gated (F-010)
**Source**: rpc_app.py:1581.
```
_check_auth(authorization)
```

## 7. Excepthook Invariants

### 7.1 HOOK-INV-01 — Two-stage excepthook
**Source**: main.py:567-568 (module-level install) + 2976-2991 (main-level install).

### 7.2 HOOK-INV-02 — KeyboardInterrupt preservation
**Source**: main.py:558-560 + 2979-2981.

### 7.3 HOOK-INV-03 — Sentry forward never crashes app
**Source**: main.py:2984-2988.
```
try:
    from utils import sentry_setup as _sentry_setup
    _sentry_setup.capture_exception(exc_value)
except Exception:
    pass
```

## 8. Audit Script Invariants

### 8.1 AUD-INV-01 — Process-level safety net
**Source**: scripts/audit_temporary_diagnostics.py:53-79 (3 patterns).

### 8.2 AUD-INV-02 — Exit code semantics
**Source**: scripts/audit_temporary_diagnostics.py:241، 245، 249، 267.
- 0 = clean.
- 1 = at least one finding.

### 8.3 AUD-INV-03 — No escape hatch
**Source**: scripts/audit_temporary_diagnostics.py:36-38 (docstring).
لا `# noqa: TEMPDIAG`.

### 8.4 AUD-INV-04 — main.py NOT exempt
**Source**: scripts/audit_temporary_diagnostics.py:126.
```
if _is_non_production(rel) and not rel.endswith('main.py'):
```

## 9. DR Drill Invariants

### 9.1 DRD-INV-01 — Read-only on real backup
**Source**: scripts/dr_drill.py:136-144 — copy إلى scratch قَبل open.

### 9.2 DRD-INV-02 — Constant memory copy
**Source**: scripts/dr_drill.py:144 (Batch 08 / Snake.md 7.13).
```
_shutil.copyfile(backup_path, scratch)
```

### 9.3 DRD-INV-03 — WAL/SHM siblings copied
**Source**: scripts/dr_drill.py:158-171 (Batch 08 / Snake.md 7.12).

### 9.4 DRD-INV-04 — WAL checkpoint TRUNCATE
**Source**: scripts/dr_drill.py:184.
```
conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
```

### 9.5 DRD-INV-05 — Distinct exit codes
**Source**: scripts/dr_drill.py:258، 261، 275.
- 0 success، 1 test failure، 2 backup not found.

## 10. Cross-Layer Contracts (with ownership notes)

### 10.1 setup_logging happens FIRST في boot
**Lifecycle ↔ Logging**:
- main.py:2366 calls setup_logging() بَعد single-instance lock + atexit register.
- LoggingSetupError → MessageBoxW + sys.exit(1) (main.py:2367-2400).
- Subsequent boot steps assume logger functional.

**Owner**: **Logging** (provides setup_logging contract)، **Lifecycle** (orchestrates boot order).

### 10.2 Sentry init happens once في main()
**Lifecycle ↔ Logging**:
- main.py:2473 calls `_maybe_initialize_sentry()`.
- Outcome state machine handles deferred (no config yet).
- main-level `_global_excepthook` installed بَعد wiring (line 2991) — Sentry forward chain.

**ملاحظة**: لا second init call في الـ slices التي قَرَأتها [يحتاج تحقق إضافي — قد يَكون داخل `_handle_first_run`].

**Owner**: **Lifecycle** (orchestrates init)، **Logging** (provides Sentry surface).

### 10.3 history_db emits AUDIT_LOG_FAILURE
**Database ↔ Logging**:
- history_db.log() failure → consecutive_failures counter (history_db.py:212).
- threshold (3) → AUDIT_LOG_FAILURE event (history_db.py:222-229).
- BUG-06 atomic latch (lines 211-218).
- F-15 latch rollback (lines 230-235).
- H-06 reset on success (lines 186-191).
- Tray subscribes [يحتاج تحقق].

**Owner**: غير-مَحسوم. Database stores rows، Logging concerns observability of failure.

### 10.4 launcher.set_init_error → /health + /rpc
**Communication ↔ Lifecycle ↔ Logging**:
- launcher.py R6-13 calls `rpc_app.set_init_error(message)` على DB init failure [يحتاج تحقق — لم أقرأ launcher.py].
- /health reads via `_get_init_error` (rpc_app.py:1584).
- /rpc returns 503 (rpc_app.py:1627-1635).

**Owner**: rpc_app.py module-level (Communication file)، state semantics = Logging concern (observability of init failure).

### 10.5 settings_window builds report + redacts
**UI ↔ Logging**:
- settings_window manually assembles report (settings_window.py:846-910).
- MUST call `redact_text(report_text)` (settings_window.py:921-922).
- F-008 fix pinned this AST-checked.

**Owner**: UI builds (assembles + displays)، Logging owns redaction primitive.

### 10.6 scheduler forwards exceptions to Sentry
**Services ↔ Logging**:
- scheduler `_capture_scheduler_exception` wrapper (scheduler.py:86-103).
- Sentry forward via `sentry_setup.capture_exception`.
- Defensive try/except — Sentry must never crash scheduler.

**Owner**: Services (captures + forwards)، Logging consumes (Sentry surface).

### 10.7 'rpc' logger separated from root
**Communication ↔ Logging**:
- rpc_app uses `logging.getLogger("rpc")` (rpc_app.py:53).
- propagate=False maintained by setup_logging (logger.py:349).
- rpc.log path coupling = utils/logger.py.

**Owner**: Logging owns channel + path، Communication uses logger name.

### 10.8 BASE_DIR + paths resolved by helpers
**Configuration & Identity ↔ Logging**:
- utils.helpers.BASE_DIR = source.
- LOGS_DIR = BASE_DIR / "logs" (logger.py:25).
- لو path resolution changes، logger paths follow.

**Owner**: Configuration & Identity owns paths، Logging consumes.

### 10.9 local_settings holds sentry salt
**Configuration & Identity ↔ Logging**:
- sentry_user_salt = per-machine (sentry_setup.py:155).
- 256-bit token_hex (sentry_setup.py:202-203).
- F-008 audit fix.

**Owner**: Configuration & Identity owns local_settings، Logging owns salt purpose + key naming.

### 10.10 app_config holds DSN + flag
**Configuration & Identity ↔ Logging**:
- error_reporting_enabled + sentry_dsn في app_config.
- Logging reads but doesn't write (read in main.py:2278-2288).

**Owner**: Configuration & Identity owns config، Logging consumes.

### 10.11 X-Caller-User + IP propagated to history_db ContextVars
**Communication ↔ Database (audit context)**:
- rpc_app middleware sets `history_db.current_user` + `history_db.current_ip` (rpc_app.py:1911-1912).
- R2-9 belt-and-suspenders ContextVars.
- R4-8 history_log.ip_address column.
- Default 'User' / None when not set (history_db.py:25-30).

**Owner**: Communication propagates، Database stores، Logging-flavored purpose (audit forensics).

### 10.12 DIAG-HTTPS tracer mirrored
**Lifecycle ↔ Communication ↔ Logging**:
- main.py:2403-2430 — process-wide install (sentinel `_GLOBAL_HTTP_TRACE`).
- api_client.py:351-401 — client-mode install (sentinel `_DIAG_HTTPS_TRACE_INSTALLED`).
- Both monkey-patch HTTPConnectionPool._new_conn.
- Different sentinels = both install separately.

**Owner**: غير-مَحسوم — cross-cutting observability concern.

## 11. Boot/Shutdown Lifecycle Triggers (Logging-perspective)

من قراءة فعلية:

| Event | Action | Source |
|-------|--------|--------|
| Boot step 1 | setup_logging() | main.py:2366 |
| Boot step 1 | LoggingSetupError → MessageBoxW + sys.exit(1) | main.py:2367-2400 |
| Boot step 1 | logger.info('=== Application starting ===') | main.py:2401 |
| Boot step 1.0a | DIAG-HTTPS tracer install | main.py:2410-2430 |
| Boot step 1.0 | _EARLY_INSTALL_OUTCOME log | main.py:2442-2466 |
| Boot step 1.1 | _maybe_initialize_sentry() | main.py:2473 |
| Boot step 1.x | ensure_dirs (+ DataDirectoryError handler) | main.py:2502-2548 |
| Boot step 1.2 | QApplication created | main.py:2566 |
| Boot step ? | SHOW-SPY tracer install (env-gated) | main.py:2570-2594 |
| Boot step 15 | signal handlers + signal-bridge timer | main.py:2943-2971 |
| Boot step 16 | install main-level _global_excepthook | main.py:2976-2991 |
| Boot step 16 | logger.info('=== Application ready ===') | main.py:2993 |
| Runtime exception | excepthook chain → log + Sentry | main.py:2978-2989 |
| Runtime DB failure | event_bus DB_HEALTH_DEGRADED + Sentry | history_db.py:644-663 |
| Runtime audit failure | counter + AUDIT_LOG_FAILURE event | history_db.py:204-235 |
| HTTP /diagnostic | build payload + redact | rpc_app.py:1416-1420 + utils/diagnostic.py |
| HTTP /metrics | atomic snapshot + format | rpc_app.py:1424-1570 |
| HTTP /health | atomic init_error read | rpc_app.py:1574-1592 |
| Shutdown | logger.info('=== Application exited ===') | main.py:2997 |

## 12. ما لا يَجوز كَسرُه (Critical Invariants Summary)

من قراءة فعلية:

1. setup_logging() idempotent + thread-safe (LOG-INV-01، LOG-INV-02).
2. fail-loud startup (LOG-INV-03).
3. at-least-one-observable invariant (LOG-INV-04).
4. RPC channel propagate=False (LOG-INV-06).
5. PII multi-layer scrub (SENT-INV-02).
6. include_local_variables=False (SENT-INV-03).
7. Defensive scrubber wrapper (SENT-INV-04).
8. Per-install salt (256-bit) (SENT-INV-05).
9. Skip set_user على salt failure (SENT-INV-06).
10. KeyboardInterrupt re-raise (SENT-INV-08).
11. Sentry forward never crashes app (SENT-INV-07، HOOK-INV-03).
12. Path redaction longest-first + idempotent (DIAG-INV-02).
13. redact_text exposed لـ UI (DIAG-INV-03).
14. Atomic init_error read (HEALTH-INV-01).
15. SRV-04 lock-pair for metrics (METR-INV-01).
16. Auth-gated HTTP surfaces (HEALTH-INV-03، METR-INV-05).
17. SHOW-SPY env-gated DEBUG-only.
18. audit script CI integration.
19. DR drill read-only on real backup (DRD-INV-01).
20. WAL/SHM siblings handled في DR drill (DRD-INV-03).
