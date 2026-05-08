# 08 — Excepthook Chain + Sentry Init Outcome State Machine + DIAG-HTTPS + SHOW-SPY (Touched-by Lifecycle)

> **مَلاحظة المَلكية**: المُحتَوى أَدناه يَعيش في `main.py` (3,015 سطر، Lifecycle file). هنا نُحَلِّله من زاوية Logging كـ orchestration للـ uncaught exception flow + Sentry init + observability tracers. حُلِّل أيضاً للـ Lifecycle orchestration في طبقة Lifecycle.

## 1. الغرض

تَوصيف 4 أَجزاء في main.py مَنحَها Logging-flavored:
1. Module-level `_global_exception_handler` + main-level `_global_excepthook` chain.
2. `_maybe_initialize_sentry()` + `_log_sentry_init_outcome()` — outcome state machine + KNOWN LIMITATION inline.
3. DIAG-HTTPS process-wide tracer.
4. SHOW-SPY env-gated toplevel-widget tracer.

## 2. الفكرة الأساسية

main.py يُثَبِّت **سِلسِلَة من 2 excepthooks**:

1. **Module-level excepthook** (lines 551-568) — يُسَجَّل في import time قَبل main() — يَلتَقِط exceptions في import + early code قَبل setup_logging.

2. **Main-level excepthook** (lines 2976-2991، Patch 1 #23) — يُسَجَّل بَعد كل wiring — يُضيف Sentry forwarding + يَستَدعي original chain.

Plus 2 development tracers (env-gated، DEBUG-level):
- DIAG-HTTPS (process-wide HTTP non-loopback).
- SHOW-SPY (Qt toplevel widget Show events).

Plus Sentry init **outcome state machine** مع KNOWN LIMITATION inline.

## 3. السلوكيات الفعلية (مع line numbers من main.py)

### 3.1 Module-level _global_exception_handler (lines 551-568)

من قراءة فعلية:
```
def _global_exception_handler(exc_type, exc_value, exc_tb) -> None:
    """Catch unhandled exceptions in the main thread and log them before crash.

    Without this, an unexpected exception silently terminates the process
    with no trace in the log file — making production diagnosis impossible.
    KeyboardInterrupt is intentionally re-raised (not logged) so Ctrl+C works.
    """
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_tb)
        return
    logger.critical(
        'Unhandled exception — application will terminate',
        exc_info=(exc_type, exc_value, exc_tb),
    )


_previous_excepthook = sys.excepthook
sys.excepthook = _global_exception_handler
```

**ملاحظة مُهِمَّة**: يُسَجَّل في **import time** — يَعمَل قَبل main() boot. لكن لو يَفشَل خَطَأ قَبل `setup_logging`، الـ logger لا يَملِك handlers — `logger.critical` قد يَذهَب إلى default Python configuration (عادةً stderr) [يحتاج تحقق — لم أتَحَقَّق من Python's default behavior لـ logger.critical بدون handlers].

### 3.2 _maybe_initialize_sentry() (lines 2250-2301)

من قراءة فعلية:

**Outcome states (string returns)**:
- `'failed:import:Type: msg'` — sentry_setup import error.
- `'already-enabled'` — already initialized.
- `'deferred:config-error-latched'` — `_EARLY_CLIENT_CONFIG_BROKEN` flag set.
- `'deferred:no-config-yet'` — first launch (app_config.json absent).
- `'deferred:config-error:Type: msg'` — `app_config.load()` raised ConfigError.
- `'skipped:disabled'` — `error_reporting_enabled: false`.
- `'skipped:no-dsn'` — DSN empty.
- `'failed:Type: msg'` — sentry_setup.initialize raised.
- `'initialized'` — success path.
- `'skipped:initialize-noop'` — initialize returned but is_enabled() still False.

**Pre-conditions**:
```
try:
    from utils import sentry_setup as _sentry_setup
except Exception as exc:
    return f'failed:import:{type(exc).__name__}: {exc}'
```

**Initialize call**:
```
try:
    import getpass as _getpass
    _sentry_setup.initialize(
        dsn=_dsn,
        release=app_config.APP_VERSION,
        environment=os.environ.get('TRADEM_ENV', 'development'),
        user_identifier=_getpass.getuser(),
    )
except Exception as exc:
    return f'failed:{type(exc).__name__}: {exc}'

return 'initialized' if _sentry_setup.is_enabled() else 'skipped:initialize-noop'
```

**KNOWN LIMITATION (docstring lines 2258-2262)**:
```
KNOWN LIMITATION: this helper governs when the application MAY try
``sentry_setup.initialize()``, but it does not introspect the
underlying SDK's internal state after a failed attempt. A later
retry that succeeds proves only the app-level decision flow, not
whether an earlier failure left partial SDK globals behind.
```

### 3.3 _log_sentry_init_outcome(outcome, phase) (lines 2304-2322)

من قراءة فعلية:
```
def _log_sentry_init_outcome(outcome: str, *, phase: str) -> None:
    global _SENTRY_INIT_LAST_OUTCOME
    _prev = _SENTRY_INIT_LAST_OUTCOME
    if outcome.startswith('deferred:'):
        logger.debug('Sentry init deferred during %s: %s', phase, outcome)
    elif outcome.startswith('failed:'):
        logger.warning('Sentry init skipped during %s: %s', phase, outcome)
    elif outcome == 'initialized' and _prev.startswith('failed:'):
        logger.warning(
            'Sentry initialized during %s after an earlier failed init '
            'in the same process. KNOWN LIMITATION: the app-level retry '
            'state machine does not verify whether the earlier failure '
            'left partial sentry-sdk state behind. Tripwire: if failed'
            '→initialized transitions recur in bug reports, add explicit '
            'SDK-state verification or a guarded singleton init.',
            phase,
        )
    _SENTRY_INIT_LAST_OUTCOME = outcome
```

**3 logging branches**:
- `deferred:*` → DEBUG (quiet — config not ready is expected on first launch).
- `failed:*` → WARNING (operator attention).
- `initialized` after `failed:*` → WARNING with **inline tripwire instructions**.

`_SENTRY_INIT_LAST_OUTCOME` = module-level global — initial value [قُرئ جزئياً — لم أَرَ initial assignment، likely `'unknown'` or similar].

### 3.4 Sentry init call in main() (lines 2473-2474)

من قراءة فعلية، single call:
```
_sentry_init_outcome = _maybe_initialize_sentry()
_log_sentry_init_outcome(_sentry_init_outcome, phase='startup')
```

**ملاحظة مُهِمَّة**: لم أَرَ في الـ slices التي قَرَأتها استِدعاء "late re-init بَعد first-run wizard". في الـ summary من المَهَمَّة السابقة كان مَذكور 2-call pattern (early + late)، لكن من قراءة main.py:2473 يَبدو أنه **single call** فقط. [يحتاج تحقق — هل هناك استِدعاء ثاني خارج الـ slice الذي قَرَأته؟ ربما داخل _handle_first_run].

### 3.5 DIAG-HTTPS tracer (main.py:2403-2430)

من قراءة فعلية:
```
try:
    import urllib3.connectionpool as _diag_cp
    import traceback as _diag_tb
    if not getattr(_diag_cp, '_GLOBAL_HTTP_TRACE', False):
        _diag_orig = _diag_cp.HTTPConnectionPool._new_conn

        def _diag_traced(self):
            _h = (self.host or '').strip().lower()
            if _h not in ('127.0.0.1', 'localhost', '::1'):
                logger.error(
                    'GLOBAL-HTTP: host=%s port=%s\nSTACK:\n%s',
                    self.host, self.port,
                    ''.join(_diag_tb.format_stack()),
                )
            return _diag_orig(self)

        _diag_cp.HTTPConnectionPool._new_conn = _diag_traced
        _diag_cp._GLOBAL_HTTP_TRACE = True
        logger.info('DIAG-HTTPS: process-wide HTTP tracer installed')
except Exception as _diag_exc:
    logger.warning('DIAG-HTTPS: tracer install failed: %s', _diag_exc)
```

**DIAG-HTTPS-2026-04-20**: process-wide HTTP connection tracer.
- Mirrors `api_client._install_http_connection_tracer` (api_client.py:351-401).
- Difference: api_client tracer = client-mode only (uses `_DIAG_HTTPS_TRACE_INSTALLED` sentinel). main.py tracer = process-wide (uses `_GLOBAL_HTTP_TRACE` sentinel، different name).
- Both log at ERROR for non-loopback HTTP.
- Both monkey-patch `urllib3.connectionpool.HTTPConnectionPool._new_conn`.
- Both idempotent via separate sentinels.

### 3.6 SHOW-SPY tracer (main.py:2570-2594)

من قراءة فعلية:
```
# ── SHOW-SPY: opt-in toplevel-widget tracer (F-01, was always-on diagnostic).
# Set TRADEM_SHOW_SPY=1 to enable when chasing "widget flashed before
# root.show()" bugs. Logs at DEBUG (not WARNING) so even when enabled it
# does not poison the WARNING level operators rely on for real signals.
if os.environ.get('TRADEM_SHOW_SPY'):
    from PyQt6.QtCore import QObject as _DbgQObject, QEvent as _DbgQEvent
    class _ShowSpy(_DbgQObject):
        def eventFilter(self, obj, event):
            try:
                et = event.type()
                if et == _DbgQEvent.Type.Show:
                    parent = obj.parent() if hasattr(obj, 'parent') else None
                    if parent is None:
                        cls = type(obj).__name__
                        try:
                            objname = obj.objectName() if hasattr(obj, 'objectName') else ''
                        except Exception:
                            objname = ''
                        logger.debug('SHOW-SPY: TOPLEVEL cls=%s objname=%r', cls, objname)
            except Exception:
                pass
            return False
    _app._show_spy = _ShowSpy()
    qt_app.installEventFilter(_app._show_spy)
    logger.info('SHOW-SPY: installed (TRADEM_SHOW_SPY=1)')
```

**F-01 R3**:
- Pre-fix: always-on، logged WARNING-level on every Show event.
- Post-fix: env-gated (`TRADEM_SHOW_SPY` truthy), DEBUG-level logging.
- `audit_temporary_diagnostics.py` enforces الـ pattern.

**Behavior**:
- QObject subclass + eventFilter on QApplication.
- Filter on `QEvent.Type.Show` events.
- Only logs لو `obj.parent() is None` (toplevel widgets only).
- Captures `cls = type(obj).__name__` + `objectName()`.

### 3.7 Main-level _global_excepthook (main.py:2973-2991)

من قراءة فعلية:
```
# Patch 1 (#23): route uncaught Python exceptions through the logger
# and (if enabled) Sentry. Kept after all wiring so shutdown helpers
# are in place if the hook fires during teardown.
_original_excepthook = sys.excepthook

def _global_excepthook(exc_type, exc_value, exc_tb):
    if issubclass(exc_type, KeyboardInterrupt):
        _original_excepthook(exc_type, exc_value, exc_tb)
        return
    logger.error('Uncaught exception',
                 exc_info=(exc_type, exc_value, exc_tb))
    try:
        from utils import sentry_setup as _sentry_setup
        _sentry_setup.capture_exception(exc_value)
    except Exception:  # never let reporting itself crash
        pass
    _original_excepthook(exc_type, exc_value, exc_tb)

sys.excepthook = _global_excepthook
```

**Chain order**:
1. Module-level `_global_exception_handler` installed at import time (line 568).
2. Main-level `_global_excepthook` installed بَعد wiring (line 2991).
3. `_original_excepthook = sys.excepthook` snapshots **the module-level handler** before installing the main-level one.
4. Main-level hook delegates to `_original_excepthook(exc_type, exc_value, exc_tb)` بعد Sentry forwarding.

**Result**: لو unhandled exception فُجِئَ بَعد main wiring complete:
- Main-level → ERROR log + Sentry forward + delegate to module-level.
- Module-level → CRITICAL log.
- Same exception logged twice (ERROR + CRITICAL) [يحتاج تحقق — لم أتَحَقَّق من المُخرَجات الفِعلية في tests، لكن من قراءة الكود يَبدو هذا الواضح].

**KeyboardInterrupt handling**: re-raised via `_original_excepthook` بَدَلاً من `sys.__excepthook__`. الـ module-level handler يَستَدعي `sys.__excepthook__` أيضاً، فالـ chain يَنتَهي بنفس الـ default.

### 3.8 LoggingSetupError fatal handling (main.py:2365-2400)

من قراءة فعلية:
```
try:
    app_logger.setup_logging()
except app_logger.LoggingSetupError as _log_exc:
    _fatal_detail = (
        f'TrademarkMonitor cannot start because the logging '
        f'subsystem could not be initialised.\n\n'
        f'Details: {_log_exc}\n\n'
        f'Common causes:\n'
        f'  • %LOCALAPPDATA%\\TrademarkMonitor\\logs is on a '
        f'read-only overlay (Windows Sandbox / WDAG / corporate '
        f'policy).\n'
        f'  • Antivirus has quarantined the logs folder or a '
        f'rotated log file.\n'
        f'  • The disk is full.\n'
        f'  • The build has no console AND the log file is '
        f'unwriteable, so the app would run blind to diagnostics.\n\n'
        f'Please fix the path and relaunch.'
    )
    try:
        if sys.platform == 'win32':
            import ctypes as _ctypes
            _MB_FLAGS = 0x10 | 0x40000  # MB_ICONERROR | MB_TOPMOST
            _ctypes.windll.user32.MessageBoxW(
                None, _fatal_detail,
                'TrademarkMonitor — Startup Failed',
                _MB_FLAGS,
            )
    except Exception:
        pass
    if sys.stderr is not None:
        print(f'[STARTUP FATAL] {_fatal_detail}', file=sys.stderr)
    try:
        _release_single_instance_lock()
    except Exception:
        pass
    sys.exit(1)
```

**Why no logger.critical** (docstring lines 2360-2364): logger هو ما فَشَل. stderr + native dialog هما الـ trustworthy channels في هذه اللَّحظَة.

## 4. القواعد والضمانات

### 4.1 Two-stage excepthook
**الضمان**: لا uncaught exception silent — حَتى exceptions قَبل main() loud.

**التَطبيق الحالي**: module-level (import time) + main-level (post-wiring).

### 4.2 KeyboardInterrupt preservation
**الضمان**: Ctrl+C يَعمَل (لا log + crash dialog).

**التَطبيق الحالي**: `issubclass(exc_type, KeyboardInterrupt)` في كِلا hooks → re-raise via `sys.__excepthook__` / `_original_excepthook`.

### 4.3 Sentry forwarding never crashes app
**الضمان**: Sentry SDK error لا يَكسِر التَطبيق.

**التَطبيق الحالي**: try/except حول `capture_exception` في main-level hook.

### 4.4 Sentry init outcome visibility
**الضمان**: operator يَعرِف لماذا Sentry لم يُفَعَّل.

**التَطبيق الحالي**: explicit outcome string + selective logging (debug/warning/special-case).

### 4.5 KNOWN LIMITATION inline tripwire
**الضمان**: failed→initialized transition surfaced مع instructions.

**التَطبيق الحالي**: special WARNING log في `_log_sentry_init_outcome`.

### 4.6 SHOW-SPY env-gated DEBUG-level
**الضمان**: development tracer لا يُلَوِّث WARNING في production.

**التَطبيق الحالي**: F-01 R3 — `os.environ.get('TRADEM_SHOW_SPY')` + `logger.debug`.

### 4.7 audit script enforces SHOW-SPY pattern
**الضمان**: TEMPORARY/SPY/DEBUG markers لا تَهرُب من review.

**التَطبيق الحالي**: `scripts/audit_temporary_diagnostics.py`.

### 4.8 LoggingSetupError fatal path uses native UI
**الضمان**: لو logger يَفشَل، user يَرى native MessageBoxW (لا QMessageBox، لا logger.critical).

**التَطبيق الحالي**: ctypes.windll.user32.MessageBoxW (Windows-only).

### 4.9 DIAG-HTTPS idempotent
**الضمان**: multiple installs لا يُكَرِّرون patch.

**التَطبيق الحالي**: `_GLOBAL_HTTP_TRACE` sentinel على urllib3.connectionpool module.

## 5. الـ Edge cases المُعالَجة

من قراءة فعلية:

- **KeyboardInterrupt** → re-raised via `sys.__excepthook__` في module-level، `_original_excepthook` في main-level.
- **Sentry SDK error during capture** → swallowed، `pass` في main-level hook.
- **first launch لا config** → `'deferred:no-config-yet'`.
- **`_EARLY_CLIENT_CONFIG_BROKEN`** → `'deferred:config-error-latched'`.
- **DSN empty** → `'skipped:no-dsn'`.
- **error_reporting_enabled=False** → `'skipped:disabled'`.
- **sentry_setup.initialize raises** → `'failed:Type:msg'`.
- **Sentry SDK import fails** → `'failed:import:Type:msg'`.
- **failed → initialized transition** → special WARNING (KNOWN LIMITATION inline).
- **TRADEM_SHOW_SPY=0 or unset** → SHOW-SPY skipped.
- **SHOW-SPY eventFilter raises** → swallowed (try/except).
- **DIAG-HTTPS install fails** → WARNING + continue.
- **LoggingSetupError** → MessageBoxW + stderr + release lock + sys.exit(1).
- **MessageBoxW fails** (non-Windows أو ctypes import fail) → silently ignore (line 2392).

## 6. التَعقيدات

- **Two excepthooks chained** — module-level (early imports) + main-level (post-wiring + Sentry).
- **Order of installation**: module-level في import time، main-level بَعد wiring. Same exception logged ERROR (main) + CRITICAL (module-level).
- **Sentry init = single call** في main() (line 2473) [قُرئ جزئياً — قد يَكون call ثاني في _handle_first_run، يَحتاج تحقق].
- **`_SENTRY_INIT_LAST_OUTCOME`** module-level state — persists between calls. لـ KNOWN LIMITATION detection.
- **DIAG-HTTPS sentinel = `_GLOBAL_HTTP_TRACE`** في main.py، api_client uses `_DIAG_HTTPS_TRACE_INSTALLED` — different sentinels = both can install separately.
- **SHOW-SPY = QObject subclass + eventFilter** — Qt API.
- **DIAG-HTTPS = monkey-patch HTTPConnectionPool._new_conn** — deep urllib3 integration.
- **LoggingSetupError fatal path** = native MessageBoxW (Windows-only) + stderr + release lock — bypasses logger because logger هو ما فَشَل.

## 7. كسور الحدود

من قراءة فعلية:

### 7.1 Lives in main.py (Lifecycle file)
كل المُحتَوى — excepthook chain + Sentry init + tracers + LoggingSetupError handling.

### 7.2 Direct sentry_setup imports (multiple locations)
- main.py:2265 (`_maybe_initialize_sentry`).
- main.py:2985 (`_global_excepthook`).
- defensive try/except كل مَرَّة.

### 7.3 getpass.getuser() = OS dependency (main.py:2296)
user_identifier resolution = OS-dependent (Windows username).

### 7.4 TRADEM_ENV env var (main.py:2295)
production/development determination = env-driven.

### 7.5 _EARLY_CLIENT_CONFIG_BROKEN module-level (main.py:59)
state shared between module-load + main().

### 7.6 SHOW-SPY uses _app._show_spy attribute
attached to global container `_app`.

### 7.7 DIAG-HTTPS mirrors api_client tracer
duplicate concern — Logging (process-wide) vs Communication (client-side).

### 7.8 ctypes.windll.user32.MessageBoxW (main.py:2387)
Windows-specific UI fallback. لا abstraction.

## 8. الدَليل المُختَصَر

**Implementation**: `main.py` slices:
- Module-level `_global_exception_handler` (lines 551-568).
- `_maybe_initialize_sentry` (lines 2250-2301).
- `_log_sentry_init_outcome` (lines 2304-2322).
- LoggingSetupError fatal handler (lines 2365-2400).
- DIAG-HTTPS tracer install (lines 2403-2430).
- SHOW-SPY tracer install (lines 2570-2594).
- Main-level `_global_excepthook` install (lines 2973-2991).

**Module-level state**:
- `_previous_excepthook` (line 567).
- `_SENTRY_INIT_LAST_OUTCOME` [قُرئ جزئياً — لم أَرَ initial assignment].
- `_EARLY_CLIENT_CONFIG_BROKEN` (line 59).
- `_EARLY_INSTALL_OUTCOME` (line 68).

**Markers**:
- Patch 1 (#23) — Sentry forwarding introduction.
- F-01 R3 — SHOW-SPY env-gating.
- DIAG-HTTPS-2026-04-20 — process-wide tracer.
- KNOWN LIMITATION — failed→initialized transition.
- F-002 / F-003 unification — LoggingSetupError fatal path.
- MAIN-13 — atexit safety net (single-instance lock).

**Tests**:
- `tests/test_main_role_branching.py` (sentry init outcome) [قُرئ جزئياً — لم أتَحَقَّق من تَفاصيل الـ tests].
- `tests/test_sentry_setup.py` (sentry layer tests، قُرئ كاملاً).

## 9. مَلاحظات للمستقبل

### 9.1 ما يَنتَقِل سلوكياً
- two-stage excepthook (early + late).
- KeyboardInterrupt preservation.
- Sentry forwarding never crashes app.
- explicit outcome state machine.
- KNOWN LIMITATION inline documentation + tripwire.
- env-gated + DEBUG-level development tracers.
- audit script enforcement.
- LoggingSetupError fatal path uses native UI (لا logger، لا QMessageBox).

### 9.2 ما لا يَنتَقِل بشَكله الحالي

- Excepthook chain via `_previous_excepthook` / `_original_excepthook` references.
- Module-level outcome state (`_SENTRY_INIT_LAST_OUTCOME`).
- Single-call init pattern [يحتاج تحقق هل هناك call ثاني في _handle_first_run].
- SHOW-SPY + DIAG-HTTPS في main.py (Lifecycle file).
- Direct `getpass.getuser()` for user_identifier.
- TRADEM_ENV env var (production/development).
- _app global container attribute attachment (`_app._show_spy`).
- Native `ctypes.windll.user32.MessageBoxW` Windows-specific.

### 9.3 ما هو غير مَحسوم

- ownership نِهائية لـ excepthook chain (Logging أم Lifecycle؟).
- شَكل Sentry init state machine (declarative outcome vs imperative؟).
- KNOWN LIMITATION resolution (هل SDK partial-state verification يَدخُل scope؟).
- شَكل development tracers (env-driven vs config-driven؟).
- audit script future scope (أكثر من TEMPORARY markers؟).
- شَكل user_identifier (Windows username vs UUID vs config-driven؟).
- ownership نِهائية لـ DIAG-HTTPS (mirrored بين api_client + main.py — أيهما master؟).
- `_SENTRY_INIT_LAST_OUTCOME` initial value [يحتاج تحقق — أَين يُسَجَّل initial؟].
