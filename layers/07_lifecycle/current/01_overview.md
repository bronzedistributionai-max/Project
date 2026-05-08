# 01 — نظرة عامة على Lifecycle

## 1. الغرض

طبقة Lifecycle تُنَسِّق:
- **الإقلاع** (boot orchestration): main.py 21-step sequence.
- **الإغلاق** (shutdown ordering): _quit_app + drain + cleanup.
- **إدارة العملية** (process management): single-instance lock، signal handlers، atexit hooks.
- **التَنسيق بين الطبقات** على transitions (boot، shutdown، daily reset).

## 2. الفكرة الأساسية

### 2.1 main.py = single entry point
- root file (ليس في utils/ أو modules/).
- 3,014 سطر.
- يُحَوِّل `sys.argv` إلى running application.

### 2.2 Single-instance enforcement
- Windows .lock file مع PID + msvcrt.locking.
- Show-signal coordination: لو second instance يَجد lock held، يَكتب show-signal لِيُحَرِّك المَوجود.

### 2.3 Boot ordering brittleness
21 خطوة محسوبة:
1. Single-instance lock.
2. atexit handler (MAIN-13).
3. Logging setup (F-002 / F-003).
4. HTTP tracer (DIAG-HTTPS).
5. Sentry early init.
6. Directory setup (helpers.ensure_dirs).
7. QApplication.
8. SHOW-SPY tracer (optional).
9. Early config-broken check (MAIN-02).
10. Role resolution (_resolve_role).
11. Theme load.
12. Recovery check (DB empty + backup exists).
13. _setup_database (server/standalone only).
14. _RootWindow creation.
15. _setup_services (event_bus، notifier، dialog_service، colors).
16. _setup_ui (MainWindow).
17. _setup_background (tray، scheduler، watchdog، listener، RPC).
18. First-run handler.
19. check_queue timer (1000ms).
20. Signal handlers (SIGINT/SIGTERM/SIGBREAK + Python signal bridge).
21. QApplication.exec().

### 2.4 Shutdown sequence (R5-6 + SRV-08 + G-10)
_quit_app:
1. H-01 idempotency guard.
2. User gate (import active confirmation).
3. _shutting_down latch (one-way).
4. Client-mode pre-cleanup (api_client.signal_shutdown، change_listener.stop).
5. Timer cleanup (check_queue، proxy_watchdog، sigint).
6. Import worker finalization (G-10، 10s timeout).
7. Scheduler stop.
8. RPC server / write_lock drain (server: launcher.shutdown، client: server_watchdog.stop).
9. Backup worker wait (M-20، 5s).
10. Main window cleanup (G-10، MAIN-10 null ref).
11. Tray stop.
12. Database close (server/standalone only).
13. QApplication.quit().

### 2.5 Signal handling discipline
- SIGINT/SIGTERM/SIGBREAK → flag `_shutdown_requested`، NOT direct call.
- check_queue timer (1000ms) consumes flag and runs `_quit_app()` على main thread.
- Python signal bridge (no-op timer 500ms) لـ overcome Qt signal blocking.

### 2.6 3-mode orchestration

| Mode | Boot specifics | Shutdown specifics |
|------|----------------|---------------------|
| **standalone** | DB init + scheduler.start + UI | scheduler.stop + DB close |
| **server** | DB init + scheduler.start + launcher.start_rpc_server + LAN discovery | launcher.shutdown (drain) + scheduler.stop + DB close |
| **client** | api_client.configure + health probe + change_listener.start + server_watchdog.start | api_client.signal_shutdown + change_listener.stop + server_watchdog.stop (NO local DB) |

## 3. المَكونات الأساسية

### 3.1 main.py (3,014 سطر) — **PRIMARY OWNERSHIP**

```python
# Entry point + boot
if __name__ == '__main__':
    main()

main():
    _acquire_single_instance_lock()  # MAIN-01 + MAIN-13
    atexit.register(_release_single_instance_lock)
    setup_logging()  # F-002 / F-003
    helpers.ensure_dirs()  # F-002
    qt_app = QApplication(sys.argv)
    role = _resolve_role()  # MAIN-02 + MAIN-11 + MAIN-12 + MAIN-16
    _setup_database()  # R6-13 (skip in client mode)
    _app.root = _RootWindow()
    _setup_services()
    _setup_ui()
    _setup_background()  # tray + scheduler + RPC
    _handle_first_run()
    _start_check_queue_timer()  # MAIN-15
    _install_signal_handlers()  # F-018
    qt_app.exec()
    _shutdown_epilog()
```

**Key functions**:
- `_resolve_role()` — role detection (lines 339-546).
- `_acquire_single_instance_lock()` (line 671).
- `_quit_app()` — shutdown sequence (lines 1501-1691).
- `_daily_reset()` — midnight reset orchestrator (lines 1077-1196).
- `_drain_queue()` — notification queue (lines 1202-1219).
- `check_queue()` — main timer tick (1000ms).
- `_request_shutdown()` — signal handler.
- `_RootWindow.closeEvent` (Batch 09) — minimize-to-tray.

### 3.2 server/launcher.py (869 سطر) — **shared with Communication**

```python
start_rpc_server() flow:
  1. _acquire_pid_lock()  # F-06
  2. rpc_app.configure() + change_log subscribe
  3. _resolve_tls_paths()  # SRV-TLS-RACE
  4. F-26 plaintext refusal check
  5. uvicorn thread spawn (daemon)
  6. F-002 wait for server.started flag
  7. lan_discovery.start_responder()

shutdown() flow:
  1. lan_discovery.stop_responder()
  2. uvicorn graceful drain (R5-6)
  3. write_lock probe (P2 F-11)
  4. Force exit
  5. Thread join (LCH-02)
  6. Change-log unsubscribe (F-046)
  7. PID lock release (SRV-08)
```

**Markers**: F-06، F-002، R6-13، R5-6، SRV-08، LCH-02، LCH-03، F-26، F-046، SRV-TLS-RACE.

### 3.3 modules/tray.py (524 سطر) — **primary UI**

```python
setup(root, callbacks)  # HI-6 callback validation
start()                  # show icon
stop()                   # TRY-01 cleanup
set_error_icon() / set_normal_icon()  # F-16 thread-safe
show_balloon(title, msg)  # Batch 01 thread-safe via QueuedConnection

# Event handlers:
_on_breaker_opened_event()
_on_breaker_closed_event()
_on_reset_failed_event()
_on_db_health_degraded_safe()  # F-07 R3 throttled 1/300s
```

**Lifecycle role**: setup() called once في boot، stop() called في _quit_app. Tray-icon-specific lifecycle، NOT application lifecycle.

### 3.4 utils/startup_manager.py (212 سطر) — **primary Configuration & Identity**

documented في `06_configuration_and_identity/current/08_startup_manager.md`. Lifecycle relation:
- Auto-startup decision (HKCU\Run entry).
- Frozen-only execution.
- MAIN-11 always-quote.

### 3.5 server/cutover_verify.py (122 سطر) — **primary Communication**

documented في `04_communication/current/07_server_lifecycle.md`. Lifecycle relation:
- Post-merge audit tool (R7-3).
- Read-only.
- لا lifecycle role في normal boot/shutdown.

## 4. السلوكيات load-bearing الأساسية

### 4.1 MAIN-13 atexit handler
Ensures _release_single_instance_lock() fires على EVERY sys.exit() path.

### 4.2 MAIN-15 QTimer parent
QTimers parented to root/qt_app لـ Qt cleanup ordering.

### 4.3 H-01 _shutting_down one-way latch
Idempotency guard. NEVER reset to False.

### 4.4 F-002 / F-003 logging fail-loud
LoggingSetupError → native MessageBoxW + lock release + sys.exit(1).

### 4.5 F-002 helpers.ensure_dirs fail-loud
DataDirectoryError → native dialog + lock release + sys.exit(1).

### 4.6 R6-13 DB init error visibility
database.initialize() failure → critical dialog + return False (short-circuits boot).

### 4.7 R5-6 graceful drain
write_lock drain probe + uvicorn graceful + force_exit fallback.

### 4.8 G-10 import slot stop ordering
Import workers stopped + window cleanup + DB close.

### 4.9 MAIN-11 late-wizard restart
Detect role=client save AFTER module-load → process restart with TRADEM_LATE_WIZARD_RESTART_ENV.

### 4.10 MAIN-02 fail-closed على config corrupt
Config exists but unreadable → critical dialog + sys.exit(1) (prevent silent client→standalone demotion).

### 4.11 MAIN-08 separate sentinels
Distinct `_daily_reset_gave_up_date` from success state.

### 4.12 F-021 backup worker capture
TOCTOU fix on shutdown wait.

### 4.13 F-018 SIGINT timer cleanup
Stop bridge timer on shutdown.

### 4.14 F-022 backoff reset on new day
_daily_reset retries reset across calendar boundary.

### 4.15 PERF-01 drain limit
_MAX_DRAIN_BATCH = 50 لـ prevent UI freeze.

### 4.16 CR-03 bounded queue
Notification queue 1000 max.

### 4.17 CR-04 wrap each setup stage
Fail one → fail all (don't half-init).

### 4.18 F-016 declare window refs
Catch typos via assignments.

### 4.19 Batch 09 MainWindow cleanup
_RootWindow.closeEvent triggers cleanup.

### 4.20 R3-4 first-run wizard flow
Modal dialog + return value gating (Accepted vs Cancelled).

### 4.21 R4-13 Component C role resolution
3-role detection.

### 4.22 R5-5 server clock sanity check
Before scheduler.start.

### 4.23 R9-4 fail loud on invalid role
Unknown role → critical + exit.

### 4.24 F-006 drain write_lock pre-shutdown

### 4.25 F-008 api_client signal shutdown

### 4.26 CF-1 change_listener cooperative stop
2s timeout.

### 4.27 Batch 03 MIDNIGHT_RESET_REQUESTED
event_bus event handler on main thread (F-12).

### 4.28 F-04 history cleanup moved to scheduler
Cleared from main.

### 4.29 F-009 re-read config after wizard
invalidate_cache() pattern.

### 4.30 F-012 atomic backup .tmp + os.replace

### 4.31 F-013 explicit close (not context manager)
Backup connection.

### 4.32 F-015 limit drain batch (UI freeze prevention)

### 4.33 Issue 012 UTC stamp for backup filename
DST-safe.

### 4.34 P2 F-11 try_acquire(timeout) instead of acquire()

### 4.35 H-01 re-entry guard
Check _shutting_down.

### 4.36 M-01 threshold cache owned by logic.py
NOT main.

### 4.37 M-14 show-signal check (no throttle)

### 4.38 M-20 wait for backup worker during shutdown

### 4.39 DIAG-HTTPS process-wide HTTPS tracer

### 4.40 SHOW-SPY toplevel-widget tracer (F-01)

### 4.41 Batch 04 SIGTERM handler
Process manager support.

### 4.42 R2-7 drain write_lock after RPC shutdown

### 4.43 F-001 audit: never strand user on failed respawn

### 4.44 F-02 _shutting_down gate cleanup
INVARIANT: NEVER reset to False.

### 4.45 F-003 events_subscribed flag (tray)
Guard against double-subscribe.

### 4.46 F-07 R3 DB_HEALTH_DEGRADED throttled balloon (tray)
1 per 300s.

### 4.47 HI-6 TypedDict callback contract (tray)
Validate at setup.

### 4.48 TRY-01 tray cleanup pre-hide
Block signals + removePostedEvents لـ prevent ghost tray.

### 4.49 Batch 09 QPainter try/finally
Prevent painter lock deadlock.

### 4.50 Patch 1 #19 optional welcome_wizard callback (tray)
Re-open first-run.

## 5. ما يَنتقل سلوكياً (preview)

> التَفاصيل في 16. مُجَرَّد preview:

- 21-step boot sequence + 13-step shutdown.
- Single-instance lock + show-signal pattern.
- atexit handler + signal handlers (Unix + Windows).
- 3-mode role-based orchestration.
- _shutting_down one-way latch.
- check_queue timer + drain limit + bounded queue.
- Late-wizard restart with env var loop guard.
- Daily reset backoff + give-up sentinel.
- Fail-closed على config corrupt + DB init failure + logging failure + dir creation failure.
- 30+ historical fixes encoded.

## 6. ما لا يَنتقل بشكله الحالي (preview)

> التَفاصيل في 16:

- 3,014-line main.py monolithic.
- Module-level globals (`_app`).
- Mixed concerns (boot + shutdown + check_queue + daily reset + role resolution + UI orchestration).
- Hardcoded boot sequence ordering.
- Windows-specific single-instance lock.
- Manual atexit + signal handler wiring.
- Late-wizard restart workaround.
- 21-step ordering brittleness.
- Direct UI imports (MainWindow، FirstRunDialog، إلخ).
- Direct service imports (scheduler، notifier، tray، api_client).
