# 12 — Known Issues (Active) + Tripwires + Gaps

## 1. الغرض

تَوصيف القضايا المَعروفة التي **لم تُحَل بعد** في current، أو التي قُبِلَت كـ KNOWN LIMITATIONs مع tripwires، أو gaps في التَوثيق/الاختبار.

## 2. KNOWN LIMITATIONs (قُبِلَت بحدود)

### 2.1 LCH-LIM-01 — atexit guarantee on os._exit()
**القضية**: atexit handlers لا تُستدعى لو process تَنتَهي بـ `os._exit()` أو SIGKILL أو هَنغ.

**Tripwire**: إذا process killed externally، PID lock يَبقى — تَخفيف عبر MAIN-04 stale-lock takeover (next start يَكتشف PID dead).

**Why**: لا يُمكِن الاعتماد على atexit في كل سيناريو. F-12 daily reset سيُستأنَف عند next start بسبب F-022 backoff reset on new day.

**How to apply**: في future، ضع cleanup logic في multiple paths (signal handler + _quit_app + atexit + stale-lock detection).

### 2.2 LCH-LIM-02 — Windows-only single-instance lock
**القضية**: msvcrt.locking يَعمل على Windows فقط. لا cross-platform support.

**Tripwire**: لا يَتم تَشغيل التَطبيق على Linux/macOS حالياً — لو حاولْنا، _acquire_single_instance_lock() ستَفشل بـ ImportError.

**Why**: المشروع مُصَمَّم لـ Windows desktop. PyInstaller bundle لا يُنتِج لـ Linux/macOS.

**How to apply**: في future، إذا cross-platform مَطلوب، استخدم fcntl للـ Unix أو portable locking library (filelock).

### 2.3 LCH-LIM-03 — Late-wizard env var dependency
**القضية**: MAIN-11 late-wizard restart يَعتمد على environment variable `TRADEM_LATE_WIZARD_RESTART_ENV` كـ loop guard.

**Tripwire**: لو env var لُغِيَت بـ external tool أو fail-to-set، loop ممكن.

**Why**: workaround لـ `_install_module_aliases` sys.modules monkey-patch — restart بعد wizard يُحدِّث aliases.

**How to apply**: في future، حذف الـ aliases نَهائياً → wizard restart غير مَطلوب.

### 2.4 LCH-LIM-04 — MAIN-08 give-up sentinel persistence
**القضية**: بعد 15 daily reset failures، daily_reset يَتَوَقَّف نَهائياً (سَنتيًال persists طوال process lifetime).

**Tripwire**: User intervention مَطلوب — restart التَطبيق لإعادة تَفعيل daily reset.

**Why**: تَجَنُّب infinite retry loops عند DB schema corruption.

**How to apply**: لا يُعتَبَر bug — هو design choice. Document في user-facing message.

### 2.5 LCH-LIM-05 — F-018 bridge timer cost
**القضية**: 500ms no-op timer يَعمل dائماً لـ Python signal delivery على Windows.

**Tripwire**: لا direct CPU cost ملموس (no-op)، لكن battery impact على laptops.

**Why**: ضَروري لـ SIGINT/SIGTERM handlers تُستَدعى تحت Qt event loop على Windows.

**How to apply**: في future، استخدم QSignalEvent native handling (لو متوفر) بَدَلاً من Python signals.

### 2.6 LCH-LIM-06 — main.py 3,014 lines monolithic
**القضية**: main.py = 3,014 سطر، monolithic، صَعب الصيانة.

**Tripwire**: تَعديل أي boot/shutdown step قد يَكسر hidden dependency.

**Why**: تَطَوَّر تاريخياً — refactor لم يُجرَ.

**How to apply**: في future، تَقسيم إلى:
- `lifecycle/boot.py` (boot orchestration).
- `lifecycle/shutdown.py` (shutdown orchestration).
- `lifecycle/signal_handlers.py` (signal + atexit).
- `lifecycle/single_instance.py` (lock).
- `lifecycle/check_queue.py` (main loop).
- `lifecycle/daily_reset.py` (F-12).

### 2.7 LCH-LIM-07 — `_app` global container coupling
**القضية**: `_app` is module-level global — يَحوي ~25 attributes (refs لـ services، windows، timers).

**Tripwire**: testing يَتَطَلَّب reset/mock للـ `_app`. Refactoring يَكسر downstream code.

**Why**: pragmatic choice لتَوسيع scope بدون function signatures طويلة.

**How to apply**: في future، استخدم DI container أو AppContext class.

### 2.8 LCH-LIM-08 — Manual 21-step boot ordering
**القضية**: dependencies بين steps مُضَمَّنة في الـ ordering (e.g. event_bus.set_root must precede subscribe).

**Tripwire**: تَغيير الترتيب يَكسر invariants غير-مُوَثَّقَة.

**Why**: لا dependency graph صَريح.

**How to apply**: في future، declarative DAG للـ boot dependencies.

### 2.9 LCH-LIM-09 — Manual 13-step shutdown ordering
**القضية**: G-10 + R5-6 + SRV-08 ordering مَفروضَة manual.

**Tripwire**: نَسيان step أو إعادة ترتيب يَكسر guarantees.

**Why**: لا reactive teardown framework.

**How to apply**: في future، lifecycle.scope() context manager + reactive cleanup.

### 2.10 LCH-LIM-10 — _shutting_down latch lifecycle
**القضية**: latch one-way — لا reset to False ever (H-01 invariant).

**Tripwire**: لا re-boot في same process. مَفروض restart.

**Why**: تَجَنُّب race conditions في teardown.

**How to apply**: لا تُحاول reset. بَدَلاً من ذلك، always full process restart.

## 3. Tripwires (متى يَنكَسر النِظام)

### 3.1 TW-01 — Boot ordering violations
**Symptom**: AttributeError or NoneType في early boot.

**Cause**: تَغيير ترتيب الـ 21 step بدون فهم dependencies.

**Mitigation**: docstring في كل _setup_X() function يَذكُر prerequisites.

### 3.2 TW-02 — Shutdown ordering violations (G-10)
**Symptom**: DB writes after close_all() → crash.

**Cause**: scheduler.stop() قبل import worker stop.

**Mitigation**: G-10 marker في _quit_app() comments.

### 3.3 TW-03 — Daily reset on background thread
**Symptom**: SQLite errors أو UI corruption.

**Cause**: F-12 violation — daily reset triggered من غير main thread.

**Mitigation**: F-12 marker + assert in _daily_reset() entry.

### 3.4 TW-04 — atexit fires while Qt running
**Symptom**: hangs أو segfault.

**Cause**: atexit calls Qt code بَعد QApplication destroyed.

**Mitigation**: atexit handler يَستخدم direct file ops فقط (لا Qt).

### 3.5 TW-05 — Signal handler reentrance
**Symptom**: deadlock أو state corruption.

**Cause**: signal handler يَستَدعي Qt code مُباشرة.

**Mitigation**: F-018 flag + main-thread processing pattern.

### 3.6 TW-06 — Late wizard restart loop
**Symptom**: infinite restart cycle.

**Cause**: MAIN-11 env var لم تُمسَح.

**Mitigation**: env var loop guard + MAIN-12 cancel handling.

### 3.7 TW-07 — PID lock takeover false positive
**Symptom**: takeover legitimate running instance.

**Cause**: stale PID detection بناءً على pid existence فقط.

**Mitigation**: MAIN-04 + show-signal IPC raise existing window.

### 3.8 TW-08 — Backup worker timeout
**Symptom**: backup partially written → corruption.

**Cause**: shutdown يَنتَظِر backup فقط timeout.

**Mitigation**: backup uses SQLite Online Backup API (atomic).

### 3.9 TW-09 — Tray cleanup race
**Symptom**: tray icon ghost بعد quit.

**Cause**: Windows API delay في tray icon removal.

**Mitigation**: TRY-01 7-step cleanup + Qt.processEvents().

### 3.10 TW-10 — Server launcher PID lock release before unsubscribe
**Symptom**: stale change_log subscribers.

**Cause**: SRV-08 violation.

**Mitigation**: F-046 unsubscribe BEFORE _release_pid_lock().

## 4. Gaps في التَوثيق

### 4.1 GAP-01 — لا dependency diagram للـ 21-step boot
عَدَم وُجود مَخطَّط visual يَعرِض dependencies.

### 4.2 GAP-02 — لا state machine للـ _shutting_down
state transitions موصوفة في prose، لا diagram.

### 4.3 GAP-03 — لا checklist لإضافة boot step جديد
كيفية إضافة step بأمان غير-مُوَثَّقَة.

### 4.4 GAP-04 — لا checklist لإضافة shutdown step جديد
G-10 + R5-6 + SRV-08 ordering غير-مَشروحَة في dev guide.

### 4.5 GAP-05 — daily reset failure modes غير-مُوَثَّقَة كاملة
ما الذي يَحدُث لو DB locked? لو scheduler dead? لو UI thread blocked?

### 4.6 GAP-06 — atexit interaction مع Qt destruction غير-مُوَضَّحة
متى QApplication مَدمَّر vs atexit fires?

### 4.7 GAP-07 — late-wizard restart workaround ليس له design rationale documented
"لماذا restart بَدَلاً من reload aliases?" غير-مَجاب.

## 5. Gaps في الاختبار

### 5.1 GAP-08 — لا integration test للـ full boot sequence
unit tests للأَجزاء، لا full boot flow.

### 5.2 GAP-09 — لا integration test للـ full shutdown sequence
G-10 + R5-6 + SRV-08 لا verified end-to-end.

### 5.3 GAP-10 — لا test للـ daily_reset retry/give-up logic
MAIN-08 sentinel غير-مُختَبَر.

### 5.4 GAP-11 — لا test للـ stale-lock takeover
MAIN-04 logic لم يُختَبَر مع real running process.

### 5.5 GAP-12 — لا test للـ late-wizard restart loop
MAIN-11 + env var loop guard غير-مُختَبَر.

### 5.6 GAP-13 — لا test للـ signal handler delivery
F-018 bridge timer + signal delivery غير-مُختَبَر.

### 5.7 GAP-14 — لا test للـ check_queue main loop
PERF-01 bounded drain (50/200) غير-مُختَبَر مع high load.

## 6. Issues مَفتوحَة

### 6.1 ISSUE-LCH-01 — main.py refactor غير-مُجَدوَل
3,014 سطر، monolithic. يَحتاج تَقسيم.

### 6.2 ISSUE-LCH-02 — late-wizard restart workaround يَحتاج إزالة
sys.modules monkey-patch dependencies في import time. حذفها يُلغي restart need.

### 6.3 ISSUE-LCH-03 — signal handling cross-platform
Windows-only msvcrt.locking + Python signal bridge timer. لا Linux/macOS support.

### 6.4 ISSUE-LCH-04 — `_app` global container refactor
يَحتاج DI container أو AppContext class.

### 6.5 ISSUE-LCH-05 — manual ordering → declarative
21-step boot + 13-step shutdown manual ordering. DAG declarative أفضل.

### 6.6 ISSUE-LCH-06 — service mode (Windows service installation)
حالياً user-session فقط. لا support لـ NT service mode.

### 6.7 ISSUE-LCH-07 — telemetry للـ boot/shutdown stages
لا metrics لزمن كل step. صَعب identification للـ bottlenecks.

### 6.8 ISSUE-LCH-08 — atexit safety net duplication
MAIN-13 cleanup يُكَرَّر في multiple sys.exit() paths. DRY مَطلوب.

## 7. Cross-Layer Issues

### 7.1 CLI-LCH-01 — Lifecycle ↔ Database boot ordering
recovery check قَبل initialize. لو recovery fails، fallback ambiguous.

### 7.2 CLI-LCH-02 — Lifecycle ↔ Communication shared launcher.py
ownership غير-مَحسوم — Lifecycle (process) أم Communication (transport)?

### 7.3 CLI-LCH-03 — Lifecycle ↔ Services scheduler R5-4 heartbeat
heartbeat owned by scheduler، not Lifecycle. cross-layer awareness مُحَدَّد.

### 7.4 CLI-LCH-04 — Lifecycle ↔ UI MainWindow direct import
main.py يَستورد MainWindow مُباشرة. تَغيير UI structure يَكسر main.

### 7.5 CLI-LCH-05 — Lifecycle ↔ cross-cutting write_lock drain
launcher يَستخدم write_lock في shutdown. ownership cross-cutting.

## 8. مَلاحظات للمُستَقبَل

### 8.1 ما يَجِب الحَل في future
- main.py refactor (LCH-LIM-06).
- late-wizard restart removal (LCH-LIM-03 + ISSUE-LCH-02).
- declarative ordering (LCH-LIM-08 + LCH-LIM-09 + ISSUE-LCH-05).

### 8.2 ما يُمكِن الإبقاء عليه (KNOWN LIMITATIONs مَقبولة)
- atexit limitation (LCH-LIM-01).
- Windows-only (LCH-LIM-02، إلا لو cross-platform مَطلوب).
- MAIN-08 give-up (LCH-LIM-04 — design choice).

### 8.3 ما يَحتاج قَرار
- service mode (ISSUE-LCH-06).
- cross-platform support (LCH-LIM-02).
- DI container vs AppContext (LCH-LIM-07).
