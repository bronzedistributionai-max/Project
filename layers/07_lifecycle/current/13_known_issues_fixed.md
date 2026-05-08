# 13 — Known Issues (Fixed) — Historical Markers

## 1. الغرض

تَوصيف القضايا التي حُلِّت في current، مع markers تاريخيَّة (MAIN-NN، F-NN، LCH-NN، TRY-NN، SRV-NN، إلخ).

## 2. Single-Instance Lock — MAIN-NN Series

### 2.1 MAIN-01 — BASE_DIR + %TEMP% fallback
**Issue**: BASE_DIR قد يُكون non-writable في PyInstaller bundle.

**Fix**: Try BASE_DIR، fallback to %TEMP%، fail-loud لو الاثنين فَشِلا.

### 2.2 MAIN-02 — Fail-closed on config corrupt
**Issue**: corrupt config → silent default إلى client mode.

**Fix**: raise ConfigError + dialog + sys.exit بَدَلاً من silent fallback.

### 2.3 MAIN-03 — PID write before truncate
**Issue**: truncate قبل write → empty PID file بين steps → race.

**Fix**: write PID first، fsync، then truncate excess (atomic).

### 2.4 MAIN-04 — Stale-lock takeover
**Issue**: previous instance crashed، lock file remains، new instance refused.

**Fix**: check PID alive — لو dead، takeover (overwrite + own).

### 2.5 MAIN-05 — Show-signal IPC raise existing window
**Issue**: second instance رُفِض، لكن user يُريد raise existing window.

**Fix**: signal file (`.show`) — second instance writes، first reads + raises.

### 2.6 MAIN-06 — Signal file cleanup
**Issue**: signal file يَتراكَم.

**Fix**: cleanup كل عَمَلية show + atexit.

### 2.7 MAIN-07 — Lock release atexit hook
**Issue**: lock file remains بعد graceful shutdown.

**Fix**: atexit registers `_release_single_instance_lock()`.

### 2.8 MAIN-13 — atexit safety net
**Issue**: sys.exit() paths مُتَعَدِّدَة، lock leakage.

**Fix**: atexit hook رَئيسي يُدير cleanup من أي exit path.

### 2.9 MAIN-14 — Exception during lock acquire
**Issue**: exception أثناء acquire → partial state.

**Fix**: try/finally guards + best-effort cleanup.

### 2.10 MAIN-15 — Multiple lock acquire calls
**Issue**: idempotent semantics مَفقودَة.

**Fix**: check `_app.lock_handle is not None` first.

## 3. Role Resolution — MAIN-NN Series

### 3.1 MAIN-11 — Late-wizard restart workaround
**Issue**: first-run wizard يَتَطَلَّب config update، لكن sys.modules aliases مُجَمَّدَة.

**Fix**: env var-guarded restart بعد wizard completion.

### 3.2 MAIN-12 — Honor wizard cancel
**Issue**: cancel wizard → app يَستمر مع invalid config.

**Fix**: cancel → sys.exit(0) clean exit.

### 3.3 MAIN-16 — Role change detection
**Issue**: role changed بعد wizard، لكن client/server modules مُحَمَّلة بالفعل.

**Fix**: detect role change → restart المُتَعَلِّق.

### 3.4 MAIN-08 — Daily reset give-up sentinel
**Issue**: infinite retry على DB schema corruption.

**Fix**: 15 failures → set sentinel → stop retrying.

### 3.5 MAIN-10 — Wizard role validation
**Issue**: wizard accepted invalid role string.

**Fix**: 3-role schema enum (R4-13) — solo، server، client.

## 4. Daily Reset — F-NN Series

### 4.1 F-12 — Main-thread atomic_reset
**Issue**: cases_db.atomic_reset_notified() called من scheduler thread → SQLite errors.

**Fix**: dispatch to main thread via QMetaObject.invokeMethod أو check_queue.

### 4.2 F-022 — Backoff reset on new calendar day
**Issue**: backoff state persisted across days → reset never tried على day 2.

**Fix**: detect calendar day change → reset backoff index to 0.

### 4.3 F-001 — Audit don't reset on every entry
**Issue**: backoff index reset on every check_queue tick → infinite retries fast.

**Fix**: only reset on new day OR successful reset.

### 4.4 PERF-01 — Bounded stale drain
**Issue**: queue drain unbounded → blocks main thread.

**Fix**: cap drain at 50 items per tick (200 stale).

### 4.5 F-02 — Daily reset trigger paths
**Issue**: only one trigger path (timer) — لو timer fails، lost.

**Fix**: dual trigger — check_queue tick + MIDNIGHT_RESET_REQUESTED event.

### 4.6 F-006 — Reset signature persistence
**Issue**: re-reset same day if app restarted.

**Fix**: persist last reset signature في settings_db.

### 4.7 F-008 — Reset notification
**Issue**: user لا يَعلم أن reset حَدَثَ.

**Fix**: balloon notification + log.

### 4.8 F-009 — Reset audit log
**Issue**: لا audit للـ resets.

**Fix**: history_db entry لكل reset attempt + result.

## 5. Signal Handling — F-NN Series

### 5.1 F-018 — Python signal bridge timer
**Issue**: SIGINT لا تُسَلَّم تحت Qt event loop على Windows.

**Fix**: 500ms no-op QTimer يُتيح Python signal delivery.

### 5.2 F-021 — atexit ordering
**Issue**: cleanup hooks في wrong order.

**Fix**: register في reverse order of needs (LIFO).

### 5.3 F-019 — Excepthook + Sentry forwarding
**Issue**: unhandled exceptions silent.

**Fix**: sys.excepthook → log + Sentry capture.

### 5.4 F-020 — atexit best-effort
**Issue**: atexit hook raises → app hangs.

**Fix**: try/except wrap كل cleanup step.

## 6. Server Launcher — F-NN + LCH-NN + SRV-NN Series

### 6.1 F-06 — OS lock authoritative
**Issue**: PID file content صَدَّق source — race على read/write.

**Fix**: OS file lock authoritative، PID content advisory.

### 6.2 F-002 — Startup validation
**Issue**: uvicorn thread crash silent — LAN advertised before bind.

**Fix**: 5s wait for `server.started` flag + worker exception capture + thread alive check.

### 6.3 F-046 — Unsubscribe before release
**Issue**: PID lock released before unsubscribe → next start saw stale subscribers.

**Fix**: SRV-08 ordering — unsubscribe FIRST، then release.

### 6.4 F-26 — Plaintext refusal
**Issue**: token sent over plaintext HTTP على non-loopback.

**Fix**: refuse non-loopback HTTP unless `tls_required: false`.

### 6.5 R5-6 — Graceful drain
**Issue**: in-flight requests killed mid-shutdown.

**Fix**: should_exit + monitor connections_count + write_lock probe + force_exit.

### 6.6 R6-13 — DB init error visibility
**Issue**: server up + DB broken = silent.

**Fix**: 503 على /health + log at WARNING.

### 6.7 SRV-08 — Cleanup ordering
**Issue**: race between PID release and next start.

**Fix**: ordering — drain → unsubscribe → unfreeze → release.

### 6.8 SRV-TLS-RACE — actual_bind_host
**Issue**: TLS auto-gen used wrong hostname → cert mismatch.

**Fix**: pass actual_bind_host explicitly to _resolve_tls_paths().

### 6.9 LCH-02 — Thread join check
**Issue**: zombie uvicorn threads silent.

**Fix**: thread.join(timeout=2.0) + WARNING لو is_alive() بعد timeout.

### 6.10 LCH-03 — Release failure log promotion
**Issue**: PID unlink failure logged at DEBUG → invisible.

**Fix**: WARNING — operator يَرى filesystem/permission issues.

## 7. Tray Lifecycle — TRY-NN + Batch + Patch Series

### 7.1 TRY-01 — Cleanup pre-hide (7-step)
**Issue**: tray icon ghost على Windows.

**Fix**: 7-step cleanup — set `_quitting` flag → disconnect signals → stop blink timers → hide → setVisible(False) → setIcon(QIcon()) → processEvents.

### 7.2 HI-6 — TypedDict callback validation
**Issue**: callback dict missing keys → AttributeError في tray init.

**Fix**: TypedDict validation + ensure all keys present.

### 7.3 F-07 R3 — DB_HEALTH balloon throttle
**Issue**: balloon spam على frequent DB_HEALTH events.

**Fix**: throttle to 1 per 300s.

### 7.4 F-16 — Thread-safe icon swap
**Issue**: icon swap من background thread → crash.

**Fix**: dispatch to main thread via QMetaObject.invokeMethod.

### 7.5 Batch 09 — QPainter try/finally
**Issue**: QPainter.end() not called → resource leak.

**Fix**: try/finally wrap painter ops.

### 7.6 Batch 01 — Thread-safe show_balloon
**Issue**: show_balloon من background thread → crash.

**Fix**: dispatch to main thread.

### 7.7 Patch 1 #19 — Optional welcome_wizard
**Issue**: welcome_wizard callback required → crash لو not provided.

**Fix**: optional + None check.

### 7.8 Issue 012 — Tray menu update race
**Issue**: menu rebuild أثناء click → stale entries.

**Fix**: rebuild only on demand + lock.

## 8. Boot/Shutdown Flow — Batch + R-NN Series

### 8.1 Batch 03 — F-12 main-thread enforcement
**Issue**: atomic_reset_notified called from scheduler thread.

**Fix**: F-12 — main-thread-only execution.

### 8.2 Batch 04 — Boot ordering critical
**Issue**: subscribe called before set_root.

**Fix**: explicit ordering — set_root → subscribe.

### 8.3 Batch 06 — Write-lock probe في shutdown
**Issue**: shutdown يَتَجاوَز in-flight writes.

**Fix**: write_lock.acquire(timeout) probe قبل force_exit.

### 8.4 Batch 09 — _RootWindow.closeEvent hides
**Issue**: close button quits app بَدَلاً من minimize.

**Fix**: closeEvent → hide() + ignore() — minimize-to-tray.

### 8.5 G-10 — Import slot stop ordering
**Issue**: import worker writing to DB أثناء close_all → corruption.

**Fix**: app_state.signal_import_cancel() + wait_for_import_idle() قبل close_all.

### 8.6 R5-5 — Server mode wait-for-port
**Issue**: client mode boot قَبل server bind.

**Fix**: client mode polls server health قبل boot continues.

### 8.7 R3-4 — First-run wizard flow
**Issue**: wizard لا تُظهَر على first-run.

**Fix**: detect missing config → show wizard → restart-or-continue.

### 8.8 R4-13 — 3-role schema
**Issue**: role free-text → invalid values.

**Fix**: enum — solo، server، client.

### 8.9 R9-4 — Sentry init early
**Issue**: exceptions في boot قبل Sentry → lost.

**Fix**: Sentry init في step 2 (before any boot logic).

## 9. Concurrent Behavior — H-NN + CR-NN Series

### 9.1 H-01 — _shutting_down one-way latch
**Issue**: shutdown re-entrancy → state corruption.

**Fix**: latch one-way — set True، never reset to False.

### 9.2 CR-03 — Bounded notification queue
**Issue**: notification queue unbounded → memory leak.

**Fix**: cap at 1000 entries — drop oldest.

### 9.3 CR-04 — Drain queue idempotent
**Issue**: re-entry into _drain_queue() → duplicate processing.

**Fix**: re-entry guard flag.

### 9.4 CF-1 — Configuration first-load atomicity
**Issue**: config read أثناء write → partial state.

**Fix**: atomic write + read-after-write verify.

## 10. Cross-Cutting Fixes

### 10.1 P2 F-11 — Show-signal pattern
**Issue**: second instance fails silently.

**Fix**: signal file IPC + bring-to-front.

### 10.2 M-01 — Module-load role detect
**Issue**: late role detect after imports → wrong client/server modules loaded.

**Fix**: detect role at module-load (before any service imports).

### 10.3 M-14 — Module alias for client/server
**Issue**: import api_client should resolve to client OR server stub.

**Fix**: sys.modules monkey-patch at module-load.

### 10.4 M-20 — Module-level globals init
**Issue**: globals init in wrong order → AttributeError.

**Fix**: explicit init function + ordering documented.

### 10.5 SHOW-SPY — Show-signal monitoring
**Issue**: signal file watcher race.

**Fix**: spy QFileSystemWatcher + read+ack pattern.

### 10.6 DIAG-HTTPS — Diagnostics HTTPS support
**Issue**: diagnostics tool HTTP-only.

**Fix**: support HTTPS + cert validation.

### 10.7 F-003 — Change-log subscription per-server-start
**Issue**: subscribers from previous server linger.

**Fix**: subscribe على start، unsubscribe على stop.

### 10.8 F-016 — Boot logging
**Issue**: boot failures silent — only crash visible.

**Fix**: structured boot log entries + Sentry breadcrumbs.

## 11. Summary Table

| Marker | Category | Issue | Fix |
|--------|----------|-------|-----|
| MAIN-01 | Single-instance | BASE_DIR fallback | %TEMP% fallback |
| MAIN-03 | Single-instance | PID write race | write→fsync→truncate |
| MAIN-04 | Single-instance | Stale lock | takeover detection |
| MAIN-05 | Single-instance | Show-signal | signal file IPC |
| MAIN-08 | Daily reset | Infinite retry | 15-failure sentinel |
| MAIN-11 | Role resolution | Late wizard | env-guarded restart |
| MAIN-12 | Role resolution | Wizard cancel | clean exit |
| MAIN-13 | atexit | Safety net | atexit hook |
| MAIN-16 | Role resolution | Role change | restart relevant |
| F-001 | Daily reset | Backoff reset | only on new day |
| F-002 | Server launcher | Startup race | 5s wait + thread check |
| F-018 | Signal | Qt signal bridge | 500ms no-op timer |
| F-12 | Daily reset | Main-thread | dispatch to main |
| F-022 | Daily reset | Backoff persistence | reset on new day |
| F-046 | Server launcher | Unsubscribe ordering | before release |
| F-26 | Server launcher | Plaintext refuse | non-loopback fail |
| F-06 | Server launcher | PID lock authority | OS lock |
| R5-5 | Communication | Server boot wait | client polls health |
| R5-6 | Communication | Graceful drain | should_exit + force_exit |
| R6-13 | Database | DB init error | 503 on /health |
| SRV-08 | Server launcher | Cleanup ordering | unsubscribe→release |
| SRV-TLS-RACE | Server launcher | TLS hostname | actual_bind_host |
| LCH-02 | Server launcher | Thread join | WARNING on alive |
| LCH-03 | Server launcher | Release failure | WARNING log |
| TRY-01 | Tray | Ghost icon | 7-step cleanup |
| HI-6 | Tray | Callback dict | TypedDict |
| F-07 R3 | Tray | Balloon spam | 1/300s throttle |
| F-16 | Tray | Icon swap | main-thread |
| Batch 03 | Daily reset | F-12 | main-thread enforce |
| Batch 04 | Boot | Ordering | set_root→subscribe |
| Batch 06 | Shutdown | Write-lock | probe before force |
| Batch 09 | UI | _RootWindow close | hide + ignore |
| G-10 | Shutdown | Import worker | cancel + wait |
| H-01 | Shutdown | Re-entrancy | one-way latch |
| CR-03 | Notifications | Unbounded queue | 1000 cap |
| CR-04 | Drain | Re-entry | guard flag |
| PERF-01 | check_queue | Unbounded drain | 50/200 cap |
| Issue 012 | Tray | Menu race | rebuild on demand |
| Patch 1 #19 | Tray | Optional callback | None check |

## 12. ملاحظة عامة

كل marker يُمَثِّل bug أو weakness حُلَّ في commit مُحَدَّد. الأسماء تَكشف:
- **MAIN-NN**: main.py-related fixes.
- **F-NN**: cross-cutting fixes (Foundation).
- **R-NN**: Release-related fixes (boot/shutdown).
- **TRY-NN**: tray-specific fixes.
- **SRV-NN**: server-launcher specific.
- **LCH-NN**: launcher-specific (post-rename).
- **HI-NN**: hardening initiative.
- **CR-NN**: concurrency fixes.
- **G-NN**: graceful shutdown ordering.
- **H-NN**: handler/latch invariants.
- **PERF-NN**: performance fixes.
- **Batch NN**: bundled fixes في single commit.
- **Patch N #M**: numbered fixes في patch series.
- **Issue NNN**: GitHub-issue-style numbering.

في future، تَوحيد naming convention يُوصى به.
