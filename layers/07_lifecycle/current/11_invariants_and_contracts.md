# 11 — Invariants & Cross-Layer Contracts

## 1. الغرض

تَوصيف الـ invariants التي تَمرّ عبر Lifecycle + cross-layer contracts (مَن يَملك ماذا).

## 2. Lifecycle-owned Invariants

### 2.1 21-step boot sequence
**Owner**: main.py.
**Behavior**: ordered initialization من single-instance lock إلى qt_app.exec().

### 2.2 13-step shutdown sequence (R5-6 + SRV-08 + G-10)
**Owner**: main.py.
**Behavior**: idempotent → user gate → latch → workers → scheduler → drain → cleanup → DB close.

### 2.3 H-01 _shutting_down one-way latch
**Owner**: main.py.
**Behavior**: NEVER reset to False. INVARIANT.
**Tripwire**: any code path that resets = bug.

### 2.4 MAIN-13 atexit handler
**Owner**: main.py.
**Behavior**: lock released على EVERY sys.exit() path.

### 2.5 MAIN-15 QTimer parent
**Owner**: main.py.
**Behavior**: timers parented to root/qt_app لـ Qt cleanup ordering.

### 2.6 F-018 SIGINT bridge timer
**Owner**: main.py.
**Behavior**: 500ms no-op timer لـ allow Python signal delivery between Qt events.

### 2.7 Signal handler safety
**Owner**: main.py.
**Behavior**: handlers set flag، NOT direct _quit_app() call.

### 2.8 MAIN-01 BASE_DIR + %TEMP% fallback
**Owner**: main.py single-instance lock.

### 2.9 MAIN-03 PID write before truncate
**Owner**: main.py.

### 2.10 MAIN-04 stale-lock takeover
**Owner**: main.py.

### 2.11 MAIN-05 stale show-signal cleanup
**Owner**: main.py.

### 2.12 MAIN-07 force-remove lock file
**Owner**: main.py.

### 2.13 MAIN-14 catch-any-exception على lock acquire
**Owner**: main.py.

### 2.14 MAIN-08 give-up sentinel (daily reset)
**Owner**: main.py.
**Behavior**: separate _daily_reset_gave_up_date sentinel.

### 2.15 MAIN-10 null window ref pre-cleanup
**Owner**: main.py.

### 2.16 MAIN-11 late-wizard restart with env var loop guard
**Owner**: main.py.

### 2.17 MAIN-12 honor wizard cancel
**Owner**: main.py.

### 2.18 MAIN-16 role change detection (welcome wizard)
**Owner**: main.py.

### 2.19 F-021 backup worker TOCTOU fix
**Owner**: main.py.

### 2.20 F-022 backoff reset on new day
**Owner**: main.py.

### 2.21 F-001 audit don't reset on every entry
**Owner**: main.py.

### 2.22 F-02 _shutting_down gate cleanup INVARIANT
**Owner**: main.py.

### 2.23 PERF-01 / F-015 drain limit (50 / 200)
**Owner**: main.py.

### 2.24 CR-03 bounded notification queue (1000)
**Owner**: main.py.

### 2.25 CR-04 wrap setup stages
**Owner**: main.py.

### 2.26 F-016 declare window refs
**Owner**: main.py.

### 2.27 R3-4 first-run wizard flow
**Owner**: main.py + UI.

### 2.28 R4-13 Component C 3-role schema
**Owner**: Configuration & Identity (defines)، main.py (consumes).

### 2.29 R5-5 server clock sanity check
**Owner**: main.py (boot-time check).

### 2.30 R9-4 fail loud on invalid role
**Owner**: main.py.

### 2.31 F-006 + R2-7 drain write_lock
**Owner**: main.py + cross-cutting write_lock.

### 2.32 F-008 api_client signal shutdown
**Owner**: main.py + Communication.

### 2.33 CF-1 change_listener cooperative stop
**Owner**: Communication (change_listener)، main.py orchestrates.

### 2.34 Batch 03 / Snake.md 6.3 MIDNIGHT_RESET_REQUESTED event flow
**Owner**: scheduler publishes، main.py consumes (F-12 main-thread).

### 2.35 F-04 history cleanup moved to scheduler
**Owner**: scheduler (Services).
**Lifecycle relation**: cleared from main.

### 2.36 F-009 re-read config after wizard
**Owner**: main.py + Configuration.

### 2.37 F-012 atomic backup .tmp + os.replace
**Owner**: scheduler (auto_backup) + main.py (manual backup).

### 2.38 F-013 explicit close (not context manager)
**Owner**: backup workers.

### 2.39 Issue 012 UTC stamp for backup filenames
**Owner**: scheduler + main.py.

### 2.40 P2 F-11 try_acquire(timeout) instead of acquire()
**Owner**: main.py shutdown.

### 2.41 H-01 re-entry guard في check_queue
**Owner**: main.py.

### 2.42 M-01 threshold cache owned by logic.py
**Lifecycle relation**: cleared from main.

### 2.43 M-14 show-signal check (no throttle)
**Owner**: main.py.

### 2.44 M-20 wait for backup worker during shutdown
**Owner**: main.py.

### 2.45 DIAG-HTTPS process-wide HTTPS tracer
**Owner**: main.py (diagnostic).

### 2.46 SHOW-SPY toplevel-widget tracer
**Owner**: main.py (diagnostic، gated by env var).

### 2.47 Batch 04 SIGTERM handler
**Owner**: main.py.

### 2.48 Batch 09 _RootWindow.closeEvent
**Owner**: main.py (minimize-to-tray policy).

### 2.49 Tests pinned للـ critical invariants
- MAIN-13 atexit.
- F-018 SIGINT timer.
- H-01 idempotency.
- F-021 backup TOCTOU.
- F-022 backoff reset.

### 2.50 Recovery flow (DB empty + backup → restore offer)
**Owner**: main.py + database.

## 3. Cross-Layer Contracts (مُلكية مُتَّقاسَمة)

| Contract | Owners | Lifecycle Role |
|----------|--------|-----------------|
| **F-12 main-thread atomic_reset_notified** | cross-cutting + main thread executor | main.py executes (lifecycle policy: main thread only) |
| **R5-4 heartbeat scheduler→rpc_app** | scheduler (Services) + rpc_app (Communication) | NOT Lifecycle-owned (mentioned for completeness) |
| **R3-5 backup write_lock prohibition** | scheduler (Services) + DB | NOT Lifecycle-owned |
| **R5-6 graceful drain** | main.py + launcher.py | shared (Lifecycle + Communication) |
| **SRV-08 cleanup ordering** | launcher.py | shared with Communication |
| **G-10 import slot stop ordering** | main.py + scheduler | Lifecycle owns workflow، Services owns implementation |
| **Lock ordering write_lock → cycle_lock** | cross-cutting + Repository | Lifecycle consumer (drain pre-shutdown) |
| **F-006 + F-008 + CF-1 client cleanup ordering** | main.py + api_client + change_listener | shared with Communication |
| **F-014 reconciliation** | scheduler + file_manager + cases_db | NOT Lifecycle-owned |
| **Patch 1 #20 atomic purge** | scheduler + cases_db + file_manager | NOT Lifecycle-owned |
| **F-017 generation guard** | column_meta_db + import_validator + import_writer | NOT Lifecycle-owned |
| **F-018 tombstone race** | cases_db + import_writer | NOT Lifecycle-owned |
| **F-021 batched updates** | case_service + cases_db | NOT Lifecycle-owned |
| **F-011 staging heartbeat (mitigation)** | upload_staging | NOT Lifecycle-owned |
| **F-001 / F-6 lock ordering** | cross-cutting | Lifecycle respects (drain order) |
| **R7-1 ContextVar per-request scope** | app_state (Identity) | NOT Lifecycle-owned |
| **F-012 ContextVar replaces freeze/unfreeze** | app_state (Identity) | NOT Lifecycle-owned |
| **R6-13 DB init error visibility** | main.py + launcher.py + database + rpc_app | shared (Lifecycle + Communication + Database) |
| **F-26 tls_required default True** | app_config (Identity) + launcher.py | NOT Lifecycle-owned |
| **MAIN-14 plaintext token validation** | app_config (Identity) | NOT Lifecycle-owned |
| **F-27 + F-027 entropy + integrity** | secret_store (Identity) | NOT Lifecycle-owned |
| **F-004 entropy lock** | secret_store (Identity) | NOT Lifecycle-owned |
| **CB-01 + Batch 07 / Snake.md 6.18 dual-clock breaker** | circuit_breaker (Reliability) | NOT Lifecycle-owned |
| **CR-01 atomic import** | import_writer (Services) | NOT Lifecycle-owned |
| **TLS pinning + invite codec** | Communication / Security | NOT Lifecycle-owned |

## 4. Behavioral Flows (Multi-Layer)

### 4.1 Boot Flow (Lifecycle perspective)

```
main.py:
  │
  ├── Step 1: Single-instance lock (MAIN-01 + MAIN-13 + MAIN-14)
  ├── Step 2: atexit registration (MAIN-13)
  ├── Step 3: Logging setup (F-002 / F-003)
  ├── Step 4: HTTP tracer (DIAG-HTTPS)
  ├── Step 5: Sentry early init (Logging & Diagnostics)
  ├── Step 6: helpers.ensure_dirs (Configuration & Identity F-002)
  ├── Step 7: QApplication
  ├── Step 8: SHOW-SPY tracer (optional)
  ├── Step 9: Early config-broken check (MAIN-02)
  ├── Step 10: _resolve_role
  │     ├── First-run wizard (R3-4) لو needed
  │     ├── api_client.configure (Communication، client mode)
  │     ├── Health probe + version check (Communication)
  │     ├── install_into_sys_modules (Communication)
  │     └── Defensive post-check (MAIN-02 / MAIN-16)
  ├── Step 11: load_theme_qss (UI)
  ├── Step 12: Recovery check (DB + UI)
  ├── Step 13: _setup_database (DB، server/standalone)
  ├── Step 14: _RootWindow (UI)
  ├── Step 15: _setup_services
  │     ├── event_bus.set_root (Communication)
  │     ├── notifier.set_root (Services)
  │     ├── colors.set_settings_reader (UI)
  │     └── event_bus.subscribe (Communication)
  ├── Step 16: _setup_ui (UI MainWindow)
  ├── Step 17: _setup_background
  │     ├── tray.setup + start (Services / UI)
  │     ├── R5-5 server clock sanity (server/standalone)
  │     ├── scheduler.init + start (Services)
  │     ├── launcher.start_rpc_server (Communication، server)
  │     ├── server_watchdog.start (Communication، client)
  │     ├── change_listener.start (Communication، client)
  │     └── _start_proxy_watchdog_timer (defensive، client)
  ├── Step 18: _handle_first_run
  ├── Step 19: check_queue timer (MAIN-15)
  ├── Step 20: signal handlers (Batch 04 + F-018)
  └── Step 21: qt_app.exec()
```

### 4.2 Shutdown Flow (Lifecycle perspective)

```
_quit_app:
  │
  ├── 1. H-01 idempotency
  ├── 2. User gate (import active)
  ├── 3. _shutting_down latch (NEVER reset, F-02 INVARIANT)
  ├── 4. Client cleanup (F-008 + CF-1)
  │     ├── api_client.signal_shutdown
  │     └── change_listener.stop (2s timeout)
  ├── 5. Timer cleanup (F-018)
  │     ├── _check_queue_timer.stop
  │     ├── _proxy_watchdog_timer.stop (client)
  │     └── _sigint_timer.stop
  ├── 6. Import worker (G-10، 10s timeout)
  │     ├── app_state.signal_import_cancel
  │     └── app_state.wait_for_import_idle (F-18 Qt pump)
  ├── 7. scheduler.stop (Services)
  ├── 8. RPC drain (Communication، server)
  │     ├── launcher.shutdown (R5-6 + SRV-08 + LCH-02)
  │     └── write_lock.acquire(timeout=30) (P2 F-11)
  ├── 8b. server_watchdog.stop (Communication، client)
  ├── 9. Backup worker wait (M-20 + F-021، 5s timeout)
  ├── 10. Main window cleanup (G-10 + MAIN-10)
  ├── 11. tray.stop (Services / UI، TRY-01)
  ├── 12. database.close_all (DB، server/standalone)
  └── 13. qt_app.quit
  │
  └── (atexit)
       └── _release_single_instance_lock (MAIN-13 + MAIN-07)
```

### 4.3 Daily Reset Flow

```
Trigger 1: check_queue tick (every 1s)
  └── _daily_reset()

Trigger 2: scheduler MIDNIGHT_RESET_REQUESTED (Batch 03 / Snake.md 6.3)
  └── event_bus → main thread (F-01 marshaller)
        └── _on_midnight_reset_requested
              └── _daily_reset()  [F-12 main thread]

_daily_reset:
  ├── H-01 re-entry guard
  ├── Client-mode short-circuit
  ├── F-022 reset on new day
  ├── MAIN-08 give-up sentinel check
  ├── Idempotency check (today == _last_reset_date)
  ├── Backoff per-cycle check (3 retries)
  ├── F-001 audit don't reset on every entry
  ├── try:
  │     ├── cases_db.atomic_reset_notified  [F-12 main thread]
  │     ├── settings_db.set_value(LAST_RESET_DATE)
  │     ├── event_bus.publish(DAILY_RESET_OK)
  │     └── _drain_stale_notifications (PERF-01 bounded 200)
  ├── except:
  │     ├── increment _daily_reset_attempts_today
  │     ├── if >= 15 (MAIN-08): set _daily_reset_gave_up_date
  │     └── event_bus.publish(DAILY_RESET_FAILED)
```

### 4.4 Signal Handling Flow

```
OS sends signal (SIGINT/SIGTERM/SIGBREAK):
  │
  ▼
_request_shutdown(signum, frame)  [Python signal thread]
  └── _app._shutdown_requested = True
  │
  ▼
F-018 bridge timer (500ms) wakes up Qt
  │
  ▼
check_queue() ticks (1000ms) [main thread]
  │
  ├── if _shutdown_requested:
  │     _shutdown_requested = False
  │     if _quit_app():
  │         qt_app.quit()
  │
  └── ...
  │
  ▼
qt_app.exec() returns
  │
  ▼
sys.exit(exit_code)
  │
  ▼
atexit handler fires (MAIN-13)
  └── _release_single_instance_lock
```

## 5. Known Limitations (with Tripwires)

### 5.1 H-01 _shutting_down INVARIANT
- DO NOT reset to False في any code path.
- Tripwire: F-02 INVARIANT.

### 5.2 MAIN-11 late-wizard restart workaround
- Process restart relies على env var preservation.
- KNOWN LIMITATION: launcher discarding env breaks loop guard.

### 5.3 MAIN-13 atexit safety net
- Only fires على sys.exit() — NOT os._exit().
- Restart paths use os._exit() intentionally.

### 5.4 MAIN-08 give-up sentinel persists
- _daily_reset_gave_up_date persists.
- F-022 doesn't auto-clear (intentional).
- Operator manual intervention may be needed.

### 5.5 Single-instance lock = Windows-specific
- msvcrt.locking.
- لا cross-platform abstraction.

### 5.6 21-step boot ordering brittleness
- Removing/reordering = breaks dependencies.
- لا declarative ordering.

### 5.7 _app module-level globals
- ~25 attributes.
- testing complexity.

### 5.8 _RootWindow.closeEvent minimize-to-tray
- Hardcoded policy.
- لا user toggle (close vs minimize).

### 5.9 Hardcoded retry/backoff thresholds
- Daily reset 3/15.
- Backoff [60، 120، 240، 600].
- Various timeouts (5s، 10s، 30s، 2s).

### 5.10 Sentry retry state
- Failed → initialized transition doesn't verify partial SDK state.
- KNOWN LIMITATION (line 2258).

## 6. ملاحظات للمستقبل

كل invariant + contract في هذا التقرير يَنتقل سلوكياً. الـ implementations تُحَسَّم في `future/`. لكن:

- المالك النهائي لكل cross-layer contract يَجِب أن يَكون مُحَدَّداً.
- الـ tripwires يَنتقلون كـ documented constraints.
- الـ KNOWN LIMITATIONs يَنتقلون كـ explicit gaps.
- الـ behavioral flows يَنتقلون كـ guarantees، لا كـ implementation recipes.
- 21-step boot + 13-step shutdown = sequence MUST preserve dependency ordering (مَكان الـ code قد يَتَغَيَّر).
- F-12 main-thread invariant = enforcement mechanism مَفتوح (Qt event-bus marshaller، أو other).
- Late-wizard restart workaround = depends on Communication redesign (sys.modules monkey-patch).
- launcher.py ownership = single owner needed.
- tray.py ownership = primary UI، lifecycle integration secondary.
