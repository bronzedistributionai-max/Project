# 02 — Main Entry Point (`main.py`)

## 1. الغرض

`main.py` (3,014 سطر) = entry point الوحيد للتَطبيق. يَحوي كل boot orchestration + shutdown sequence + check_queue main loop + signal handling + daily reset + role resolution + single-instance lock.

**PRIMARY OWNERSHIP** للـ Lifecycle layer.

## 2. الفكرة الأساسية

### 2.1 Single responsibility
Docstring (lines 1-6): "Entry point for initialization، wiring، and orchestration. No direct SQL، monitoring logic، or UI building — only coordination."

### 2.2 21-step boot sequence
ترتيب صارم: lock → atexit → logging → tracers → Sentry → dirs → QApp → role → DB → root window → services → UI → background → first-run → check_queue timer → signal handlers → exec().

### 2.3 13-step shutdown sequence
_quit_app: idempotency → user gate → latch → client cleanup → timer cleanup → import worker → scheduler → RPC drain → backup worker → window → tray → DB → QApp.quit.

### 2.4 check_queue timer (1000ms)
Main loop tick:
- Calls `_daily_reset()`.
- Calls `_drain_queue()`.
- Consumes `_shutdown_requested` flag from signal handlers.
- NEVER stops on exception (try/except wraps each call).

### 2.5 Module-level `_app` singleton
Container للـ shared state:
- `_app.root` (QMainWindow).
- `_app.main_window` (MainWindow).
- `_app._shutting_down` (one-way latch).
- `_app._shutdown_requested` (signal flag).
- `_app._daily_reset_*` (backoff state).
- `_app._tray_available`.
- `_app._sigint_timer`.
- `_app._check_queue_timer`.
- `_app._proxy_watchdog_timer`.

## 3. السلوكيات الفعلية — Boot Sequence

### 3.1 Single-instance lock acquisition (lines 2329-2348)

```python
_acquire_single_instance_lock()  # MAIN-01 + MAIN-13
# Windows .lock file with PID + msvcrt.locking
# Fallback on failure: write show-signal + return (no error)
atexit.register(_release_single_instance_lock)  # MAIN-13: every sys.exit path
```

### 3.2 Logging setup (lines 2365-2400)

```python
try:
    setup_logging()
except LoggingSetupError:
    # F-002 / F-003: native MessageBoxW + lock release + sys.exit(1)
    _show_native_error('Logging setup failed', str(e))
    _release_single_instance_lock()
    sys.exit(1)
```

### 3.3 HTTP tracer (DIAG-HTTPS-2026-04-20، lines 2403-2430)

```python
# Process-wide urllib3 hook لـ catch non-HTTPS attempts outside loopback
# Diagnostic only، not security enforcement.
```

### 3.4 Early-install outcome report (lines 2432-2466)

Logs `_EARLY_INSTALL_OUTCOME` (success/failure of module-load proxy install for client mode).

### 3.5 Sentry early init (lines 2468-2474)

```python
_maybe_initialize_sentry()  # deferred لو no config yet
```

### 3.6 Directory setup (lines 2501-2560)

```python
try:
    helpers.ensure_dirs()
except DataDirectoryError as e:
    # F-002: native dialog + lock release + sys.exit(1)
    _show_native_error('Directory creation failed', str(e.path))
    _release_single_instance_lock()
    sys.exit(1)
```

### 3.7 QApplication creation (lines 2562-2568)

```python
qt_app = QApplication.instance() or QApplication(sys.argv)
qt_app.setQuitOnLastWindowClosed(False)  # tray mode: window close ≠ app quit
```

### 3.8 SHOW-SPY tracer (optional، lines 2570-2594)

```python
if os.environ.get('TRADEM_SHOW_SPY') == '1':
    qt_app.installEventFilter(_show_spy)  # diagnostic Toplevel-widget tracer (F-01)
```

### 3.9 Early config-broken check (MAIN-02، lines 2596-2623)

```python
if _EARLY_CLIENT_CONFIG_BROKEN:
    # config exists but unreadable (DPAPI fail، malformed JSON، schema error)
    # Prevent silent client→standalone demotion
    _show_critical_dialog('Configuration corrupt', ...)
    sys.exit(1)
```

### 3.10 Role resolution (`_resolve_role`، lines 2625-2777)

Detailed في `03_role_resolution_and_first_run.md`.

Returns "standalone" | "server" | "client".

### 3.11 Theme load (lines 2779-2787)

```python
# After QApplication exists
load_theme_qss()
```

### 3.12 Recovery check (lines 2797-2857)

```python
if database.check_recovery_needed():
    # DB empty but backup exists → offer one-click restore
    if _show_recovery_dialog():
        database.restore_from_backup()
# Skipped في client mode
```

### 3.13 _setup_database (lines 2859-2861)

```python
def _setup_database():
    if _is_client_mode():
        return  # client has no local DB
    database.initialize()  # R6-13 wrapped
    settings_db.insert_defaults()
    status_db.insert_defaults()
```

### 3.14 Root window creation (lines 2863-2867)

```python
_app.root = _RootWindow()  # QMainWindow subclass with closeEvent override (Batch 09)
_app.root.setWindowTitle('Trademark Monitor')
_app.root.resize(1200, 720)
_app.root.setMinimumSize(900, 550)
```

### 3.15 _setup_services (lines 2869-2879)

```python
def _setup_services():
    event_bus.set_root(_app.root)  # F-01 marshaller
    notifier.set_root(_app.root)
    _set_dialog_root(_app.root)
    colors.set_settings_reader(settings_db.get_color)  # DI pattern
    
    # Load last reset date from DB
    _app._last_reset_date = settings_db.get_string(SystemKeys.LAST_RESET_DATE)
    
    # Subscribe events
    event_bus.subscribe(Events.AUDIT_LOG_FAILURE, _on_audit_log_failure)
    event_bus.subscribe(Events.MIDNIGHT_RESET_REQUESTED, _on_midnight_reset_requested)
    # ... more subscriptions
```

### 3.16 _setup_ui (lines 2881-2893)

```python
def _setup_ui():
    _app.main_window = MainWindow(_app.root)
    _set_view_details_callback(_app.main_window.show_detail)
```

### 3.17 _setup_background (lines 2895-2244)

```python
def _setup_background():
    # CR-04: wrap each stage (fail one → fail all)
    
    # Tray (all modes)
    if _setup_tray():
        _app._tray_available = True
    
    # Server / standalone:
    if not _is_client_mode():
        # R5-5 server clock sanity check
        _check_server_clock_sanity()
        
        # Staging directory bootstrap
        _ensure_staging_directories()
        
        # Scheduler init + start
        scheduler.init(notification_queue)
        scheduler.start()
        
        # Server mode: launcher.start_rpc_server
        if _is_server_mode():
            launcher.start_rpc_server(...)
    
    # Client mode:
    else:
        # server_watchdog (L4)
        server_watchdog.start(api_client)
        
        # Proxy watchdog timer (defensive)
        _start_proxy_watchdog_timer()
        
        # change_listener (R3-1)
        change_listener.start()
```

### 3.18 First-run handler (lines 2902-2903)

```python
_handle_first_run()  # set FIRST_RUN flag في settings_db
```

### 3.19 check_queue timer (MAIN-15، lines 2905-2924)

```python
_app._check_queue_timer = QTimer(_app.root)  # MAIN-15 parent: Qt cleanup order
_app._check_queue_timer.setInterval(1000)  # 1s tick
_app._check_queue_timer.timeout.connect(check_queue)
_app._check_queue_timer.start()
```

### 3.20 Signal handlers (lines 2926-2971)

documented في `04_signal_handling.md`.

```python
signal.signal(signal.SIGINT, _request_shutdown)
signal.signal(signal.SIGTERM, _request_shutdown)  # Batch 04 process manager
if hasattr(signal, 'SIGBREAK'):
    signal.signal(signal.SIGBREAK, _request_shutdown)  # Windows End Task

# F-018: Python signal bridge
_app._sigint_timer = QTimer(_app.root)
_app._sigint_timer.setInterval(500)
_app._sigint_timer.timeout.connect(lambda: None)
_app._sigint_timer.start()
```

### 3.21 Show + exec (lines 2993-2995)

```python
logger.info('Application ready')
_app.root.show()
exit_code = qt_app.exec()
```

### 3.22 Shutdown epilog (lines 2997-3006)

```python
# Clean up show-signal file
_cleanup_show_signal()
# Release lock (MAIN-13: also via atexit)
_release_single_instance_lock()
sys.exit(exit_code)
```

## 4. السلوكيات الفعلية — Shutdown Sequence (`_quit_app`، lines 1501-1691)

### 4.1 H-01 idempotency guard (lines 1515-1517)

```python
if _app._shutting_down:
    return True  # already shutting down
```

### 4.2 User gate (lines 1518-1527)

```python
if app_state.is_import_active():
    if not _ask_confirmation('Import in progress. Cancel?'):
        return False  # user said No
    # User said Yes → continue
```

### 4.3 _shutting_down latch (line 1530)

```python
_app._shutting_down = True  # H-01: NEVER reset to False
```

### 4.4 Client-mode pre-cleanup (lines 1532-1555)

```python
if _is_client_mode():
    api_client.signal_shutdown()  # F-008: signal retry loop to exit
    change_listener.stop()         # CF-1: cooperative stop, 2s timeout
```

### 4.5 Timer cleanup (lines 1557-1573)

```python
_app._check_queue_timer.stop()
if _is_client_mode():
    _app._proxy_watchdog_timer.stop()
_app._sigint_timer.stop()  # F-018
```

### 4.6 Import worker finalization (G-10، lines 1575-1595)

```python
app_state.signal_import_cancel()
app_state.wait_for_import_idle(timeout=10.0)  # F-18 Qt event pumping
```

### 4.7 Scheduler stop (lines 1597-1601)

```python
scheduler.stop()  # 10s timeout
```

### 4.8 RPC server / write_lock drain (lines 1603-1630)

```python
if _is_server_mode():
    # F-006: drain write_lock pre-shutdown
    launcher.shutdown(timeout=5.0)  # R5-6 graceful drain
    
    # P2 F-11: try_acquire instead of acquire
    if write_lock.acquire(timeout=30.0):
        write_lock.release()
elif _is_client_mode():
    server_watchdog.stop()
```

### 4.9 Backup worker wait (M-20 + F-021، lines 1632-1649)

```python
# F-021 TOCTOU fix: capture backup worker ref BEFORE check
worker_ref = _app._backup_worker
if worker_ref and worker_ref.isRunning():
    worker_ref.wait(5000)  # 5s timeout
```

### 4.10 Main window cleanup (G-10 + MAIN-10، lines 1651-1666)

```python
window = _app.main_window
_app.main_window = None  # MAIN-10: null FIRST لـ prevent double-cleanup
if window:
    window.cleanup()
```

### 4.11 Tray stop (lines 1668-1672)

```python
tray.stop()  # TRY-01 cleanup
```

### 4.12 Database close (lines 1674-1682)

```python
if not _is_client_mode():
    database.close_all()  # G-10: AFTER workers stopped
```

### 4.13 QApplication quit (lines 1684-1688)

```python
qt_app.quit()  # best-effort
```

### 4.14 Return True (line 1691)

Signals success.

## 5. السلوكيات الفعلية — Main Loop (`check_queue`، lines 2233-2271)

### 5.1 Shutdown flag check (lines 2243-2251)

```python
if _app._shutdown_requested:
    _app._shutdown_requested = False  # consume
    if _quit_app():
        qt_app.quit()
    return
```

### 5.2 Daily reset call (line 2255)

```python
try:
    _daily_reset()
except Exception as e:
    logger.exception('daily_reset error')
```

### 5.3 Drain queue call (line 2259)

```python
try:
    _drain_queue()
except Exception as e:
    logger.exception('drain_queue error')
```

### 5.4 H-01 re-entry guard (line 2226)

```python
if _app._shutting_down:
    return  # don't re-enter on shutdown
```

## 6. القواعد والضمانات

### 6.1 MAIN-13 atexit handler
**الضمان**: lock released على EVERY sys.exit() path.

### 6.2 MAIN-15 QTimer parent
**الضمان**: Qt cleanup order — timers destroyed مع parent (root/qt_app).

### 6.3 H-01 _shutting_down one-way latch
**الضمان**: NEVER reset to False. INVARIANT.

### 6.4 F-002 / F-003 logging fail-loud
**الضمان**: silent boot failure على logging error مَحظور.

### 6.5 F-002 helpers.ensure_dirs fail-loud
**الضمان**: native dialog + sys.exit(1).

### 6.6 R6-13 DB init error visibility
**الضمان**: critical dialog + return False (short-circuit boot).

### 6.7 R5-6 graceful drain
**الضمان**: in-flight requests complete قبل force_exit.

### 6.8 G-10 import slot stop ordering
**الضمان**: workers stopped + window cleanup + DB close (لا workers writing during DB close).

### 6.9 MAIN-10 null window ref pre-cleanup
**الضمان**: لا double-cleanup في finally block.

### 6.10 MAIN-02 fail-closed على config corrupt
**الضمان**: silent client→standalone demotion مَحظور.

### 6.11 MAIN-08 separate sentinels
**الضمان**: distinguish "gave up" from "succeeded" في daily reset.

### 6.12 F-021 backup worker capture (TOCTOU)
**الضمان**: ref captured BEFORE check.

### 6.13 F-018 SIGINT timer cleanup
**الضمان**: bridge timer stopped على shutdown.

### 6.14 F-022 backoff reset on new day
**الضمان**: daily reset retries don't accumulate forever.

### 6.15 PERF-01 / F-015 drain limit
**الضمان**: UI لا يَتَجَمَّد على full queue.

### 6.16 CR-03 bounded queue (1000)
**الضمان**: notification queue لا يَنفَجِر.

### 6.17 CR-04 wrap setup stages
**الضمان**: fail one → fail all (لا half-init).

### 6.18 F-016 declare window refs
**الضمان**: typos caught early.

### 6.19 Batch 09 _RootWindow.closeEvent
**الضمان**: minimize-to-tray correct.

### 6.20 R3-4 first-run wizard flow
documented في 03.

### 6.21 R4-13 + R9-4 role resolution
documented في 03.

### 6.22 R5-5 server clock sanity check
**الضمان**: scheduler لا يَبدأ على wrong clock.

### 6.23 F-006 + R2-7 drain write_lock
**الضمان**: pre-DB-close drain.

### 6.24 F-008 api_client signal shutdown
**الضمان**: retry loop exits promptly.

### 6.25 CF-1 change_listener cooperative stop
**الضمان**: 2s timeout لا blocking.

### 6.26 Batch 03 MIDNIGHT_RESET_REQUESTED
**الضمان**: F-12 main-thread-only execution.

### 6.27 H-01 re-entry guard في check_queue
**الضمان**: shutdown لا يُعاد دخوله.

### 6.28 _shutting_down gate cleanup (F-02 INVARIANT)
**الضمان**: NEVER reset to False في any code path.

### 6.29 Signal handler safety
**الضمان**: SIGINT/SIGTERM لا يُنادي _quit_app() مباشرة (modal dialog deadlock).

## 7. الـ Edge cases المُعالَجة

- DB init failure → R6-13 critical dialog + return False.
- Config missing (first-run) → wizard.
- Config corrupted (MAIN-02) → critical + sys.exit(1).
- Already-running instance → write show-signal + return.
- Crash recovery (DB empty + backup) → offer restore.
- Signal during boot → flag، main thread handles.
- Version mismatch (client) → critical + exit.
- Server unreachable (client) → critical + exit.
- Proxies not installed (MAIN-02 / MAIN-16) → critical + exit.
- First-run data-loss race → MAIN-11 restart.
- Loop guard for restart → TRADEM_LATE_WIZARD_RESTART_ENV.
- Late wizard role change (MAIN-16) → restart prompt.
- Shutdown re-entry → H-01 guard.
- Shutdown user cancel (import active) → return False (don't shut down).
- Backup worker active على shutdown → M-20 wait 5s.
- Window already cleaned → MAIN-10 null ref guard.
- Tray destroyed before stop → idempotent.
- DB close while worker writing → G-10 ordering.
- Sentry retry → KNOWN LIMITATION (line 2258).

## 8. التَعقيدات

### 8.1 الحجم 3,014 سطر
Largest file. Mixes:
- Boot sequence.
- Shutdown sequence.
- check_queue main loop.
- Daily reset.
- Drain queue.
- Single-instance lock.
- Signal handling.
- Role resolution.
- First-run wizard.
- Welcome wizard re-open.
- Sentry init.
- HTTP tracer + Show spy tracer.
- _RootWindow class.
- Backup worker QThread.
- Various helpers.

### 8.2 Module-level globals (`_app` container)
~25 attributes على `_app`. testing requires careful setup/teardown.

### 8.3 21-step boot ordering brittleness
Removing/reordering = breaks dependencies.

### 8.4 Hidden contracts cross-layer
- F-12 main-thread-only atomic_reset_notified.
- R5-4 heartbeat (scheduler → rpc_app).
- R7-1 ContextVar (Communication middleware).
- Lock ordering invariant.
- Late-wizard restart env var.

### 8.5 Marker density
~50+ markers في main.py.

### 8.6 Signal handling complexity
- Python + Qt event loop coordination.
- F-018 bridge timer.
- Flag + main-thread processing.

### 8.7 Late-wizard restart workaround
- Process restart with env var loop guard.
- TRADEM_LATE_WIZARD_RESTART_ENV.
- KNOWN LIMITATION: relies على env preservation.

### 8.8 Daily reset state machine
- Backoff schedule (60s، 120s، 240s، 600s).
- 3 retries per cycle، 15 total per day.
- Give-up sentinel (MAIN-08).
- Reset on new day (F-022).

## 9. كسور الحدود

### 9.1 main.py → ALL layers
- imports من: utils، modules، server، ui.
- acceptable لأنها orchestration layer.

### 9.2 main.py manages UI directly
- creates QApplication، QMainWindow، MainWindow.
- shows dialogs (FirstRunDialog، SettingsWindow).
- acceptable لكن coupling عالي.

### 9.3 main.py knows DB schema indirectly
- imports settings_db، status_db، database.
- calls insert_defaults().
- acceptable.

### 9.4 main.py knows Communication
- imports api_client (client mode).
- imports launcher (server mode).
- imports change_listener، server_watchdog.

### 9.5 main.py knows Services
- imports scheduler، notifier، tray.

### 9.6 main.py knows Identity
- imports app_config، app_state، secret_store، setting_keys، helpers، local_settings.

### 9.7 _RootWindow custom QMainWindow
- closeEvent override (Batch 09).
- minimize-to-tray logic.
- coupling مع tray availability flag.

## 10. الدليل المختصر

**File**: `main.py` (3,014 سطر).

**Public surface**: `main()` (entry point).

**Key internal functions**:
- `_resolve_role()` — line 339.
- `_acquire_single_instance_lock()` — line 671.
- `_quit_app()` — line 1501.
- `_daily_reset()` — line 1077.
- `_drain_queue()` — line 1202.
- `check_queue()` — line 2233.
- `_request_shutdown()` — signal handler.
- `_setup_database()` — line 1980.
- `_setup_services()` — line 2869.
- `_setup_ui()` — line 2881.
- `_setup_background()` — line 2895.
- `_handle_first_run()` — line 2902.
- `_RootWindow.closeEvent` — Batch 09.

**Markers**: MAIN-01 to MAIN-16، F-001، F-002، F-003، F-004، F-006، F-008، F-009، F-012، F-013، F-015، F-016، F-018، F-021، F-022، F-02، CF-1، CR-03، CR-04، Batch 03، Batch 04، Batch 09، Issue 012، P2 F-11، H-01، G-10، M-01، M-14، M-20، PERF-01، DIAG-HTTPS، SHOW-SPY، R3-4، R4-13، R5-5، R5-6، R2-5، R2-7، R9-4، Patch 1 #19.

**State (`_app` container)**: ~25 attributes.

## 11. ملاحظات للمستقبل

### 11.1 ما يَنتقل سلوكياً
- 21-step boot sequence + 13-step shutdown.
- Single-instance lock + show-signal pattern.
- atexit + signal handlers (Unix + Windows).
- 3-mode role-based orchestration.
- _shutting_down one-way latch.
- check_queue timer + drain limit + bounded queue.
- Late-wizard restart with env var loop guard.
- Daily reset backoff + give-up sentinel.
- Fail-closed على config corrupt + DB init failure + logging failure + dir creation failure.
- MAIN-15 QTimer parent.
- MAIN-10 null window ref pre-cleanup.
- MAIN-13 atexit on every exit path.
- F-021 TOCTOU fix.
- F-018 SIGINT bridge timer.
- F-022 backoff reset.
- PERF-01 / F-015 drain limit.
- CR-04 wrap setup stages.
- Batch 09 _RootWindow.closeEvent minimize-to-tray.
- R5-5 server clock sanity check.
- F-12 main-thread-only daily reset.
- Recovery flow (DB empty + backup → restore offer).
- Sentry deferred init pattern.
- H-01 idempotency + re-entry guard.

### 11.2 ما لا يَنتقل بشكله الحالي
- 3,014-line monolithic main.py.
- Module-level `_app` globals (~25 attrs).
- Mixed concerns (boot + shutdown + main loop + reset + dialogs).
- 21-step ordering brittleness.
- Hardcoded `_RootWindow` subclass.
- Direct UI imports (MainWindow، FirstRunDialog).
- Direct service imports (scheduler، notifier، tray، api_client).
- Late-wizard restart workaround.
- Windows-specific single-instance lock.
- Manual signal handler wiring.

### 11.3 ما هو غير مَحسوم في current
- شَكل الـ entry point (main.py vs CLI tool vs service framework).
- شَكل الـ boot orchestration (manual vs DI container vs lifecycle framework).
- شَكل الـ shutdown sequence (manual ordering vs reactive teardown).
- شَكل الـ single-instance enforcement (file lock vs IPC vs DBus).
- شَكل الـ signal handling (Python+Qt vs framework-managed).
- شَكل الـ role resolution (config-based vs CLI flag vs env var).
- شَكل الـ first-run wizard (modal dialog vs workflow vs cloud onboarding).
- شَكل الـ daily reset (timer vs cron-driven vs event-driven).
- هل cross-platform support يُدعَم (macOS launchd، Linux systemd)؟
- هل multiple instances على same machine يُدعَمان؟
- هل service mode (Windows service installation) يُضاف؟
