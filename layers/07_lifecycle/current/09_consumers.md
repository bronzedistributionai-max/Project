# 09 — Consumers (Cross-Layer Dependencies)

## 1. الغرض

تَوصيف من يَستهلك Lifecycle + كيف. Lifecycle = orchestration layer، يَستهلك كل الطبقات الأخرى عند boot/shutdown.

## 2. الـ Inverse Map: Lifecycle Consumes Almost Everything

`main.py` boot sequence imports from:

### 2.1 Configuration & Identity
- `utils.app_config` — load، exists، get، invalidate_cache.
- `utils.app_state` — set/get scope، pause/resume.
- `utils.helpers` — ensure_dirs، BACKUPS_DIR، cleanup_backups.
- `utils.local_settings` — theme، START_ON_BOOT، notifications_enabled_on_this_pc.
- `utils.setting_keys` — Events، NotificationKeys، SystemKeys.
- `utils.secret_store` — indirect via app_config.
- `utils.startup_manager` — auto-startup state.

### 2.2 Communication
- `modules.api_client` — client mode (configure، resolve_endpoint، signal_shutdown، install_into_sys_modules).
- `server.launcher` — server mode (start_rpc_server، shutdown).
- `utils.change_listener` — client mode (start، stop).
- `utils.server_watchdog` — client mode (start، stop).
- `utils.write_lock` — drain على shutdown.
- `utils.event_bus` — set_root، subscribe، publish.
- `utils.tls_cert` — indirect via launcher.
- `utils.lan_discovery` — indirect via launcher.

### 2.3 Services & Jobs
- `modules.scheduler` — init، start، stop.
- `modules.tray` — setup، start، stop.
- `modules.notifier` — set_root.
- `modules.case_service` — indirect.
- `modules.file_manager` — indirect.

### 2.4 Database
- `modules.database` — initialize، close_all، check_recovery_needed، restore_from_backup.
- `modules.cases_db` — atomic_reset_notified.
- `modules.history_db` — indirect via cleanup.
- `modules.settings_db` — insert_defaults، get_string، set_value.
- `modules.status_db` — insert_defaults.

### 2.5 Business Logic
- `modules.logic` — indirect via scheduler.run_check_cycle.

### 2.6 UI
- `ui.redesign.main_window.MainWindow` — instantiated.
- `ui.redesign.detail_window.DetailWindow` — referenced.
- `ui.settings_window.SettingsWindow` — referenced.
- `ui.first_run_dialog.FirstRunDialog` — instantiated.
- `ui.dialog_service` — show_error، show_success.
- `ui.theme` — load_theme_qss.
- `_RootWindow` (custom QMainWindow within main.py).

### 2.7 Logging & Diagnostics
- `utils.logger` — setup_logging، logger.
- `utils.sentry_setup` — initialize، is_enabled، capture_exception.

## 3. Reverse: Who Consumes Lifecycle

Lifecycle is at the top of dependency hierarchy — **few things consume IT**.

### 3.1 OS / Runtime
- Windows OS — single-instance lock + signals.
- atexit hooks fire from Python runtime.
- `sys.excepthook` global.
- PyInstaller bundle (`sys._MEIPASS`).

### 3.2 main.py is the entry point
لا "consumer" of main.py within Python code (it's the entry).

### 3.3 server.launcher (touched-by) consumes Lifecycle indirectly
- Called from main.py.
- Has its own PID lock (separate from main's single-instance lock).

### 3.4 modules.tray (touched-by) consumes Lifecycle setup pattern
- Receives callbacks from main.py.
- Lifecycle of tray icon controlled by main.py.

### 3.5 _RootWindow.closeEvent (Batch 09)
- Custom QMainWindow في main.py.
- Hides instead of closes (minimize-to-tray).
- Reaches into Lifecycle policy.

## 4. Boot Flow Consumer Map

```
main.py boot:
  │
  ├── helpers.ensure_dirs()              [Configuration]
  ├── setup_logging()                     [Logging & Diagnostics]
  ├── _maybe_initialize_sentry()          [Logging & Diagnostics]
  ├── QApplication()                       [PyQt6 / UI]
  ├── _resolve_role()                      [Configuration]
  │     └── api_client.configure()         [Communication، client mode]
  ├── _maybe_initialize_sentry() (re-init) [Logging & Diagnostics]
  ├── load_theme_qss()                     [UI]
  ├── database.check_recovery_needed()     [Database]
  │     └── database.restore_from_backup() (if needed)
  ├── _setup_database()                    [Database]
  │     ├── database.initialize()
  │     ├── settings_db.insert_defaults()
  │     └── status_db.insert_defaults()
  ├── _RootWindow()                        [UI، defined في main]
  ├── _setup_services()                    [coordinator]
  │     ├── event_bus.set_root()           [Communication]
  │     ├── notifier.set_root()             [Services]
  │     ├── colors.set_settings_reader()   [UI]
  │     └── event_bus.subscribe()          [Communication]
  ├── _setup_ui()                          [UI]
  │     └── MainWindow()                    [UI]
  ├── _setup_background()                  [coordinator]
  │     ├── tray.setup()                    [Services / UI]
  │     ├── tray.start()
  │     ├── scheduler.init() / start()     [Services]
  │     ├── launcher.start_rpc_server()    [Communication، server mode]
  │     ├── server_watchdog.start()        [Communication، client mode]
  │     ├── change_listener.start()        [Communication، client mode]
  │     └── _start_proxy_watchdog_timer()  [defensive، client mode]
  ├── _handle_first_run()                   [Configuration]
  ├── _start_check_queue_timer()            [self]
  ├── _install_signal_handlers()            [self]
  └── qt_app.exec()                          [PyQt6]
```

## 5. Shutdown Flow Consumer Map

```
_quit_app:
  │
  ├── H-01 idempotency guard                [self]
  ├── User gate (import active confirm)     [UI dialog]
  ├── _shutting_down latch                  [self]
  ├── Client cleanup:
  │     ├── api_client.signal_shutdown()    [Communication]
  │     └── change_listener.stop()           [Communication]
  ├── Timer cleanup:
  │     ├── _check_queue_timer.stop()        [self]
  │     ├── _proxy_watchdog_timer.stop()     [self]
  │     └── _sigint_timer.stop()             [self]
  ├── Import worker finalization (G-10):
  │     ├── app_state.signal_import_cancel() [Configuration]
  │     └── app_state.wait_for_import_idle() [Configuration]
  ├── scheduler.stop()                       [Services]
  ├── Server / write_lock drain:
  │     ├── launcher.shutdown()              [Communication]
  │     └── write_lock.acquire(timeout)      [cross-cutting]
  ├── server_watchdog.stop()                 [Communication، client]
  ├── Backup worker wait                     [self، QThread]
  ├── Main window cleanup:
  │     ├── _app.main_window = None          [self]
  │     └── window.cleanup()                  [UI]
  ├── tray.stop()                             [Services / UI]
  ├── database.close_all()                   [Database]
  └── qt_app.quit()                          [PyQt6]
```

## 6. Cross-Layer Contract Summary (Lifecycle perspective)

| Contract | Source | Consumer | Marker |
|----------|--------|----------|--------|
| Boot ordering invariants | main.py | All layers | 21-step sequence |
| Shutdown ordering (R5-6 + SRV-08 + G-10) | main.py + launcher.py | All layers | R5-6، SRV-08، G-10 |
| _shutting_down one-way latch | main.py | scheduler، tray، DB، Communication | H-01 |
| Single-instance enforcement | main.py + launcher.py | OS | F-06، MAIN-01 |
| Signal handling discipline | main.py | OS | F-018 |
| atexit safety net | main.py | All layers | MAIN-13 |
| F-12 main-thread atomic_reset | main.py | scheduler + cases_db | Batch 03 |
| R5-4 heartbeat (cross-layer) | scheduler → rpc_app | Communication | not Lifecycle-owned |
| Lock ordering (write_lock → ...) | cross-cutting | All writers | F-001 / F-6 |
| First-run wizard flow | main.py | UI dialog | R3-4 |
| 3-role schema (R4-13) | app_config (Configuration) | main.py consumes | not Lifecycle-owned |

## 7. Refactor Impact Analysis (Lifecycle as consumer)

### 7.1 Changing Configuration & Identity APIs
- Breaks main.py boot (app_config.load، app_state.set، helpers.ensure_dirs).

### 7.2 Changing Communication APIs
- Breaks main.py client/server boot (api_client.configure، launcher.start_rpc_server، change_listener.start).

### 7.3 Changing Services & Jobs APIs
- Breaks scheduler init/start/stop، notifier setup، tray setup.

### 7.4 Changing Database APIs
- Breaks database.initialize، close_all، check_recovery_needed.

### 7.5 Changing UI APIs
- Breaks MainWindow، FirstRunDialog، dialog_service.

### 7.6 Changing main.py boot ordering
- Breaks dependencies (e.g. event_bus.set_root must precede subscribe).

### 7.7 Changing main.py shutdown ordering
- Breaks G-10 (workers stopped before DB close).

## 8. ملاحظات للمستقبل

### 8.1 ما يَنتقل سلوكياً (consumer pattern)

- main.py = orchestration entry point.
- 21-step boot sequence with dependency ordering.
- 13-step shutdown sequence with G-10 ordering.
- _shutting_down one-way latch coordinates teardown.
- Signal handling = flag + main thread processing.
- atexit safety net.
- Recovery check before DB init.
- _setup_services / _setup_ui / _setup_background coordinators.

### 8.2 ما لا يَنتقل بشكله الحالي

- 3,014-line main.py monolithic.
- Module-level `_app` globals.
- Direct UI imports (MainWindow، FirstRunDialog).
- Direct service imports.
- Hardcoded boot ordering.
- Late-wizard restart workaround.

### 8.3 ما هو غير مَحسوم في current

- شَكل الـ orchestration (main.py vs DI container vs lifecycle framework).
- شَكل الـ boot sequence (manual ordering vs dependency-injected).
- شَكل الـ shutdown sequence (manual reverse vs reactive teardown).
- شَكل الـ signal handling (Python+Qt vs framework-managed).
- شَكل الـ first-run wizard (modal dialog vs cloud onboarding).
- شَكل الـ daily reset trigger (timer vs cron vs event).
- هل services يَكونون standalone microservices أم modules؟
- هل cross-platform support يُدعَم (Linux، macOS)؟
- هل service mode يُضاف (Windows service installation)؟
