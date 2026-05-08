# 14 — Strengths (Load-Bearing Behaviors)

## 1. الغرض

تَوصيف ما يَعمَل بشكل صَحيح في current — السُلوكيات التي يَجِب أن تَنتقل إلى future كـ **مَطالب لا قابلة للتَفاوض**.

## 2. Strengths في Single-Instance Enforcement

### 2.1 OS file lock authoritative (F-06 + MAIN-04)
**ما يَعمَل**: msvcrt.locking ضَمان كَون OS هو source of truth، PID file content advisory.

**Why load-bearing**: تَجَنُّب race conditions على read/check/write للـ PID file.

**Trade-off**: Windows-only (LCH-LIM-02).

### 2.2 Stale-lock takeover (MAIN-04)
**ما يَعمَل**: previous instance crashed → next instance يَكتشف PID dead + يَستحوذ.

**Why load-bearing**: تَجَنُّب user intervention manual cleanup.

### 2.3 Show-signal IPC (MAIN-05 + P2 F-11)
**ما يَعمَل**: second instance refused، لكن يَكتب signal file → first instance يَرفع نافذته.

**Why load-bearing**: UX سَلسَة — user double-clicks shortcut → existing window raised.

### 2.4 atexit safety net (MAIN-13)
**ما يَعمَل**: atexit hook يُدير cleanup من أي sys.exit() path.

**Why load-bearing**: لا lock leakage حتى مع abrupt exits.

### 2.5 BASE_DIR + %TEMP% fallback (MAIN-01)
**ما يَعمَل**: PyInstaller-bundled non-writable BASE_DIR → fallback إلى %TEMP%.

**Why load-bearing**: install في read-only locations مَدعوم.

## 3. Strengths في Boot Sequence

### 3.1 21-step ordering enforced
**ما يَعمَل**: dependencies بين services مُحتَرَمة (event_bus.set_root before subscribe، إلخ).

**Why load-bearing**: لا late-bound NoneType failures في boot.

### 3.2 Recovery check before DB init (R6-13)
**ما يَعمَل**: database.check_recovery_needed() قَبل initialize() — restore_from_backup لو needed.

**Why load-bearing**: corrupted DB لا تَكسر boot — recovery automatic.

### 3.3 Sentry init early (R9-4)
**ما يَعمَل**: Sentry initialize قَبل أي logic — exceptions في boot مَلتَقَطَة.

**Why load-bearing**: diagnose boot failures عن بُعد.

### 3.4 First-run wizard flow (R3-4 + MAIN-11 + MAIN-12)
**ما يَعمَل**: wizard على missing config + restart-or-cancel paths.

**Why load-bearing**: user-friendly first-run experience.

### 3.5 3-role schema (R4-13)
**ما يَعمَل**: enum — solo، server، client. لا free-text.

**Why load-bearing**: type-safe role handling.

### 3.6 Module-load role detect (M-01)
**ما يَعمَل**: role determined في import time — correct client/server stubs loaded.

**Why load-bearing**: لا late-bound module swapping.

### 3.7 Theme + UI setup before window creation
**ما يَعمَل**: load_theme_qss قبل MainWindow() — initial paint correct.

**Why load-bearing**: لا flash-of-unstyled-content (FOUC).

### 3.8 _setup_services / _setup_ui / _setup_background coordinators
**ما يَعمَل**: boot logic مُجَزَّأ إلى coordinators — readability.

**Why load-bearing**: حتى مع 3,014 سطر، structure visible.

## 4. Strengths في Shutdown Sequence

### 4.1 _shutting_down one-way latch (H-01)
**ما يَعمَل**: latch set True، never reset — re-entrancy مَحظور.

**Why load-bearing**: لا state corruption في teardown.

### 4.2 Idempotency guard (H-01)
**ما يَعمَل**: _quit_app() تُستَدعى مَرَّة واحدة فقط حتى لو signal/atexit/menu ضَغَطوا في نَفس الوقت.

**Why load-bearing**: لا double-cleanup crashes.

### 4.3 G-10 import worker stop ordering
**ما يَعمَل**: signal_import_cancel + wait_for_import_idle قَبل close_all.

**Why load-bearing**: لا DB writes أثناء close — لا corruption.

### 4.4 R5-6 graceful drain
**ما يَعمَل**: should_exit + connections_count + write_lock probe + force_exit.

**Why load-bearing**: in-flight requests تَكتَمِل قَبل force.

### 4.5 SRV-08 cleanup ordering
**ما يَعمَل**: drain → unsubscribe → unfreeze → release.

**Why load-bearing**: لا stale subscribers في next start.

### 4.6 LCH-02 thread join check
**ما يَعمَل**: thread.join(timeout=2.0) + WARNING لو is_alive.

**Why load-bearing**: zombie threads detected و logged.

### 4.7 Backup worker wait
**ما يَعمَل**: shutdown يَنتَظِر backup عملية لتَكتَمِل.

**Why load-bearing**: backup atomic — لا partial files.

### 4.8 User gate (import active confirm)
**ما يَعمَل**: لو import active، prompt user before quit.

**Why load-bearing**: لا data loss غير مَتوَقَّع.

### 4.9 Tray cleanup pre-hide (TRY-01)
**ما يَعمَل**: 7-step cleanup يَمنَع ghost icons.

**Why load-bearing**: clean UX.

### 4.10 atexit safety net (MAIN-13)
**ما يَعمَل**: atexit يُكَمِّل cleanup من أي exit path.

**Why load-bearing**: defense-in-depth.

## 5. Strengths في Daily Reset

### 5.1 F-12 main-thread-only execution
**ما يَعمَل**: cases_db.atomic_reset_notified() على main thread فقط.

**Why load-bearing**: SQLite lock semantics + UI updates safe.

### 5.2 Dual trigger paths (F-02)
**ما يَعمَل**: check_queue tick + MIDNIGHT_RESET_REQUESTED event.

**Why load-bearing**: لو timer fails، event triggers reset.

### 5.3 Backoff schedule [60, 120, 240, 600]
**ما يَعمَل**: progressive retry — لا hammering DB.

**Why load-bearing**: gentle on resources.

### 5.4 MAIN-08 give-up sentinel
**ما يَعمَل**: 15 failures → stop retrying — لا infinite loop.

**Why load-bearing**: damage containment.

### 5.5 F-022 backoff reset on new day
**ما يَعمَل**: new calendar day → backoff index reset to 0.

**Why load-bearing**: previous failures لا تَمنَع today's reset.

### 5.6 F-001 audit don't reset on every entry
**ما يَعمَل**: backoff state persisted — لا reset على every check_queue tick.

**Why load-bearing**: audit-trail accurate.

### 5.7 PERF-01 bounded stale drain (50/200)
**ما يَعمَل**: drain capped — لا main-thread blocking.

**Why load-bearing**: UI responsive حتى مع large queue.

### 5.8 Reset signature persistence (F-006)
**ما يَعمَل**: last reset signature في settings_db — لا re-reset same day.

**Why load-bearing**: idempotent across restarts.

### 5.9 Reset notification (F-008)
**ما يَعمَل**: balloon notification + log لكل reset.

**Why load-bearing**: visible to user.

### 5.10 Reset audit log (F-009)
**ما يَعمَل**: history_db entry لكل attempt + result.

**Why load-bearing**: post-mortem analysis ممكن.

## 6. Strengths في Signal Handling

### 6.1 F-018 Python signal bridge timer
**ما يَعمَل**: 500ms no-op QTimer يُتيح Python signal delivery على Windows تحت Qt.

**Why load-bearing**: SIGINT/SIGTERM handlers تَعمل reliably.

### 6.2 Flag + main-thread processing
**ما يَعمَل**: signal handler يَضَع flag، main thread يَقرَأ في check_queue.

**Why load-bearing**: لا re-entrance crashes.

### 6.3 Excepthook + Sentry forwarding (F-019)
**ما يَعمَل**: unhandled exceptions → log + Sentry capture.

**Why load-bearing**: silent crashes مَنَعوا.

### 6.4 atexit best-effort wrapping (F-020)
**ما يَعمَل**: try/except حول كل atexit step — failure لا تَمنَع cleanup.

**Why load-bearing**: defense-in-depth.

### 6.5 atexit ordering (F-021)
**ما يَعمَل**: register في reverse order — LIFO cleanup.

**Why load-bearing**: dependencies respected.

## 7. Strengths في Server Launcher

### 7.1 In-process uvicorn thread model
**ما يَعمَل**: write_lock effective (cross-thread، not cross-process).

**Why load-bearing**: simpler concurrency reasoning.

### 7.2 F-002 startup validation
**ما يَعمَل**: 5s wait + worker exception capture + thread alive check.

**Why load-bearing**: لا LAN advertise قَبل bind.

### 7.3 F-26 plaintext refuse
**ما يَعمَل**: refuse non-loopback HTTP unless override.

**Why load-bearing**: token security.

### 7.4 SRV-TLS-RACE actual_bind_host
**ما يَعمَل**: TLS auto-gen يَستخدم actual hostname.

**Why load-bearing**: cert validity.

### 7.5 R6-13 DB init error visibility
**ما يَعمَل**: 503 على /health لو DB broken.

**Why load-bearing**: clients يَكتَشفوا state.

### 7.6 LCH-03 release failure WARNING
**ما يَعمَل**: PID unlink failure logged at WARNING.

**Why load-bearing**: filesystem issues visible.

## 8. Strengths في Tray Lifecycle

### 8.1 TRY-01 cleanup pre-hide
**ما يَعمَل**: 7-step ordering — لا ghost icons.

**Why load-bearing**: UX cleanliness.

### 8.2 HI-6 TypedDict callback validation
**ما يَعمَل**: missing callbacks detected at init.

**Why load-bearing**: fail-loud.

### 8.3 F-07 R3 balloon throttle
**ما يَعمَل**: DB_HEALTH balloons 1/300s.

**Why load-bearing**: لا notification spam.

### 8.4 F-16 thread-safe icon swap
**ما يَعمَل**: icon swap dispatched to main thread.

**Why load-bearing**: لا cross-thread crashes.

### 8.5 Batch 09 QPainter try/finally
**ما يَعمَل**: painter resources released.

**Why load-bearing**: لا resource leaks.

## 9. Strengths في Cross-Layer Coordination

### 9.1 Boot dependency awareness
**ما يَعمَل**: main.py يَعرف ترتيب imports وservices initialization.

**Why load-bearing**: orchestration correctness.

### 9.2 Shutdown dependency awareness
**ما يَعمَل**: main.py يَعرف ترتيب stops + closes.

**Why load-bearing**: لا data loss في teardown.

### 9.3 Role-aware boot
**ما يَعمَل**: client/server/solo paths مُمَيَّزَة.

**Why load-bearing**: 3 modes في single codebase.

### 9.4 First-run / migration handling
**ما يَعمَل**: first-run wizard + DB migration on boot.

**Why load-bearing**: smooth onboarding.

## 10. Strengths في Diagnostics

### 10.1 Boot logging
**ما يَعمَل**: structured boot log entries.

**Why load-bearing**: post-mortem analysis.

### 10.2 Sentry breadcrumbs
**ما يَعمَل**: boot/shutdown stages كـ breadcrumbs.

**Why load-bearing**: trace failures.

### 10.3 Show-signal monitoring (SHOW-SPY)
**ما يَعمَل**: QFileSystemWatcher + read+ack pattern.

**Why load-bearing**: reliable IPC.

## 11. ما يَجِب أن يَنتقل سلوكياً (Must Preserve)

### 11.1 الإصرار على F-12 main-thread invariant
داخلَ daily_reset، **لا تَستَدعي SQLite ops من threads أخرى**.

### 11.2 الإصرار على H-01 one-way latch
لا إعادة-تَعيين `_shutting_down` إلى False ever.

### 11.3 الإصرار على MAIN-13 atexit safety net
كل sys.exit() path يَجِب يُغَطَّى atexit.

### 11.4 الإصرار على F-018 signal bridge
لو Qt event loop running، Python signals تَحتاج bridge.

### 11.5 الإصرار على SRV-08 cleanup ordering
في server shutdown — drain → unsubscribe → unfreeze → release. لا تَغيير.

### 11.6 الإصرار على G-10 ordering
worker cancel + wait قَبل DB close. لا تَغيير.

### 11.7 الإصرار على R5-6 graceful drain
should_exit + monitor + force_exit. لا short-circuit.

### 11.8 الإصرار على MAIN-04 stale-lock detection
لا تَفترض lock holders alive — تَحَقَّق دائماً.

### 11.9 الإصرار على recovery check before DB init
DB recovery قَبل initialize — لا inverse.

### 11.10 الإصرار على Sentry early init
Sentry قَبل أي boot logic.

## 12. مَلاحظات للمُستَقبَل

### 12.1 ما يَنتقل سلوكياً
- جَميع 50+ load-bearing behaviors المَوصوفَة أعلاه.
- 11 must-preserve invariants (§11).
- 4 boot/shutdown/daily-reset/signal flows (من 11_invariants_and_contracts.md).

### 12.2 ما لا يَنتقل بشكله الحالي
- 3,014-line main.py monolithic.
- Module-level `_app` globals.
- Manual 21-step ordering (declarative أفضل).
- Late-wizard restart workaround.
- Windows-only msvcrt.locking (لو cross-platform مَطلوب).
