# 04 — Signal Handling

## 1. الغرض

كيف يَتَلَقَّى main.py signals (SIGINT، SIGTERM، SIGBREAK) من OS ويُجَرِّيهم بأمان مع Qt event loop.

## 2. الفكرة الأساسية

### 2.1 Signal handlers لا يُنادون _quit_app() مباشرة
**Tripwire**: signal handler runs على Python signal thread، NOT main thread. Direct _quit_app() call → modal dialog deadlock أو write_lock acquire deadlock.

### 2.2 Flag + main-thread processing
- Signal handler → set `_app._shutdown_requested = True`.
- check_queue timer (1000ms) → consume flag + run `_quit_app()` على main thread.

### 2.3 Python signal bridge (F-018)
- Qt event loop blocks Python signal delivery.
- No-op QTimer (500ms) لـ allow Python to process signals between Qt events.

### 2.4 atexit handler (MAIN-13)
Ensures `_release_single_instance_lock()` fires على EVERY sys.exit() path (including signal-induced exits).

## 3. السلوكيات الفعلية

### 3.1 Handler registration (lines 2926-2971)

```python
# SIGINT (Ctrl+C)
signal.signal(signal.SIGINT, _request_shutdown)

# SIGTERM (process manager، systemd، Task Scheduler)
signal.signal(signal.SIGTERM, _request_shutdown)  # Batch 04

# SIGBREAK (Windows End Task)
if hasattr(signal, 'SIGBREAK'):
    signal.signal(signal.SIGBREAK, _request_shutdown)
```

### 3.2 Handler implementation (lines 2938-2941)

```python
def _request_shutdown(signum, frame):
    """Signal handler. Sets flag، doesn't call _quit_app directly."""
    logger.info(f'Received signal {signum} — requesting shutdown')
    _app._shutdown_requested = True
    # Return immediately. main thread will pick up flag.
```

### 3.3 Python signal bridge (F-018، lines 2962-2971)

```python
# Qt blocks Python signal delivery while in C++ event loop.
# No-op timer fires every 500ms, giving Python a chance to process signals.
_app._sigint_timer = QTimer(_app.root)  # MAIN-15 parent
_app._sigint_timer.setInterval(500)
_app._sigint_timer.timeout.connect(lambda: None)  # no-op
_app._sigint_timer.start()
```

### 3.4 Main-thread processing (`check_queue`، lines 2243-2251)

```python
def check_queue():
    if _app._shutting_down:
        return  # H-01 re-entry guard
    
    # Consume shutdown flag
    if _app._shutdown_requested:
        _app._shutdown_requested = False  # consume
        if _quit_app():
            qt_app.quit()  # exit event loop
        return
    
    # Normal tick
    _daily_reset()
    _drain_queue()
```

### 3.5 atexit handler (MAIN-13، lines 2334-2348)

```python
import atexit

@atexit.register
def _release_single_instance_lock():
    """MAIN-13: fires on EVERY sys.exit() path."""
    try:
        if _app._lock_handle:
            msvcrt.locking(_app._lock_handle.fileno(), msvcrt.LK_UNLCK, 1)
            _app._lock_handle.close()
        if _app._lock_path:
            try:
                os.remove(_app._lock_path)  # MAIN-07: force-remove
            except OSError:
                pass  # best-effort
    except Exception:
        pass  # never raise from atexit
```

### 3.6 SIGINT handler timer cleanup (F-018، line 1569)

```python
# Inside _quit_app:
if _app._sigint_timer:
    _app._sigint_timer.stop()  # F-018: cleanup bridge timer
```

### 3.7 Global exception hook (lines 2973-2991)

```python
def _global_excepthook(exc_type, exc_value, exc_traceback):
    """Log + Sentry forwarding."""
    logger.exception('Unhandled exception', exc_info=(exc_type, exc_value, exc_traceback))
    if sentry_setup.is_enabled():
        sentry_setup.capture_exception(exc_value)
    sys.__excepthook__(exc_type, exc_value, exc_traceback)

sys.excepthook = _global_excepthook
```

## 4. القواعد والضمانات

### 4.1 Signal handler safety
**الضمان**: handlers لا يُنادون _quit_app() مباشرة.
**Tripwire**: deadlock على modal dialog أو write_lock acquire.

### 4.2 Flag-based main-thread processing
**الضمان**: shutdown سَكون على main thread (safe Qt teardown).

### 4.3 F-018 Python signal bridge
**الضمان**: SIGINT/SIGTERM لا تُؤَجَّل بسبب Qt event loop.

### 4.4 MAIN-13 atexit handler
**الضمان**: lock released على EVERY sys.exit() path (including SIGINT-induced).

### 4.5 atexit best-effort exception handling
**الضمان**: never raise من atexit.

### 4.6 MAIN-07 force-remove lock file
**الضمان**: stale lock file cleaned up.

### 4.7 Batch 04 SIGTERM support
**الضمان**: process managers (systemd، Task Scheduler) يُمكنهم قَتل التَطبيق بـ graceful shutdown.

### 4.8 Windows SIGBREAK support
**الضمان**: Task Manager "End Task" → graceful shutdown.

### 4.9 Global excepthook
**الضمان**: unhandled exceptions logged + Sentry-forwarded.

### 4.10 H-01 re-entry guard في check_queue
**الضمان**: shutdown لا يُعاد دخوله (لو مَوجود `_shutting_down`).

## 5. الـ Edge cases المُعالَجة

- SIGINT أثناء modal dialog → flag set، main thread sees on next check_queue tick.
- SIGINT أثناء write_lock acquire → flag set، release lock + check flag.
- SIGTERM من systemd → graceful shutdown.
- SIGBREAK من Task Manager → graceful shutdown.
- Multiple signals during shutdown → H-01 idempotency.
- Signal during boot (before signal handlers installed) → process termination as normal (Python default).
- atexit handler exception → suppressed (best-effort).
- Lock file removal failure → suppressed + log.
- sys.exit() during boot → atexit fires.
- os._exit() during restart → atexit DOES NOT fire (intentional — restart manages own cleanup).

## 6. التَعقيدات

### 6.1 Python + Qt signal coordination
- Qt blocks Python signal delivery.
- F-018 bridge timer = workaround.
- 500ms latency على signal pickup (acceptable for shutdown signals).

### 6.2 Cross-platform signal differences
- SIGINT: Unix + Windows (Ctrl+C).
- SIGTERM: Unix + Windows (process manager).
- SIGBREAK: Windows only.
- لا SIGHUP, SIGUSR1, SIGUSR2 على Windows.

### 6.3 Signal handler thread context
- Signal handlers run على Python "main" thread (not Qt main thread).
- Qt main thread = where exec() runs.
- Subtle distinction.

### 6.4 atexit ordering
- atexit handlers run في reverse registration order.
- _release_single_instance_lock registered FIRST → runs LAST.
- Ensures lock release after other cleanup.

### 6.5 Global excepthook + Sentry
- sys.excepthook called for unhandled exceptions.
- Sentry capture_exception called لو enabled.
- May swallow exceptions في unusual paths.

## 7. كسور الحدود

### 7.1 main.py uses signal module directly
- standard library.
- acceptable.

### 7.2 main.py uses atexit
- standard library.
- acceptable.

### 7.3 Signal handler → sets flag على `_app` global
- module-level state.

### 7.4 Cross-platform conditionals (hasattr SIGBREAK)
- Windows-specific signal.

### 7.5 Sentry integration via global excepthook
- sentry_setup module.
- cross-cutting (Logging & Diagnostics layer).

## 8. الدليل المختصر

**Functions**:
- `_request_shutdown` — line 2938.
- `_release_single_instance_lock` — atexit، line 2334.
- `_global_excepthook` — line 2973.

**State**:
- `_app._shutdown_requested` (bool).
- `_app._sigint_timer` (QTimer، F-018).
- `_app._lock_handle`، `_app._lock_path` (single-instance).

**Markers**: F-018، MAIN-13، MAIN-07، Batch 04 (SIGTERM).

**Signals handled**: SIGINT، SIGTERM، SIGBREAK (Windows).

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Signal handler safety (flag، NOT direct quit).
- Flag-based main-thread processing.
- F-018 Python signal bridge pattern.
- MAIN-13 atexit on every exit path.
- atexit best-effort exception handling.
- MAIN-07 force-remove stale lock.
- Cross-platform signal coverage (SIGINT + SIGTERM + Windows SIGBREAK).
- Global excepthook + Sentry forwarding.
- H-01 re-entry guard.
- 500ms bridge timer interval.

### 9.2 ما لا يَنتقل بشكله الحالي
- Direct signal module + atexit (vs framework-managed lifecycle).
- Module-level `_app._sigint_timer`.
- Cross-platform conditional code (hasattr SIGBREAK).
- Manual Sentry integration via excepthook.

### 9.3 ما هو غير مَحسوم
- شَكل الـ signal handling (Python signal vs framework managed).
- شَكل الـ Python+Qt signal coordination (bridge timer vs other).
- شَكل الـ shutdown sequence trigger (signal vs IPC vs message).
- شَكل الـ exception forwarding (excepthook vs middleware).
- هل cross-platform service mode يُضاف (Windows service، systemd unit)؟
- هل multi-instance signal coordination يُضاف؟
