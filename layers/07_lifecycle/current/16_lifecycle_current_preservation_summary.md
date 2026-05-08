# 16 — Lifecycle Current Preservation Summary (Closure Note)

> **هذا التَقرير = الخُلاصة الحَتمية للـ Lifecycle layer current.**
> هذه الوثيقة تُكَثِّف ما يَجِب أن يُحافَظ عليه عند الانتقال إلى future. لو لم يَكُن هناك وَقت لقراءة 15 تَقرير، اقرأ هذا.

## §0 — Ownership

### §0.1 المَلكية الأساسية لطبقة Lifecycle

| File | Lines | نوع العَلاقة | المالك الأساسي |
|------|-------|--------------|----------------|
| `main.py` | 3,014 | **Core ownership** | **Lifecycle** |
| `server/launcher.py` | 869 | Touched-by | **Lifecycle ↔ Communication (مُشْتَرَك)** |
| `modules/tray.py` | 524 | Touched-by | **UI (Lifecycle integration secondary)** |
| `utils/startup_manager.py` | 212 | Touched-by | **Configuration & Identity (Lifecycle uses)** |
| `server/cutover_verify.py` | 122 | Touched-by | **Communication (audit tool)** |

### §0.2 ما تَملِكه Lifecycle حَصرياً
- **Process boot orchestration** (21-step sequence in main.py).
- **Process shutdown orchestration** (13-step sequence in main.py).
- **Single-instance enforcement** (msvcrt.locking + show-signal IPC).
- **Signal handling** (SIGINT/SIGTERM/SIGBREAK + atexit + bridge timer).
- **check_queue main loop** (Qt timer + flag processing).
- **Daily reset trigger** (F-12 main-thread + dual paths).
- **Role resolution** (module-load + main-level + first-run wizard).

### §0.3 ما تَتَشارَكه Lifecycle مع طبقات أخرى
- **launcher.py** ↔ Communication (server bootstrap mechanics).
- **Tray cleanup ordering** ↔ UI (TRY-01 7-step).
- **G-10 import slot stop** ↔ Services & Jobs.
- **R5-6 graceful drain** ↔ Communication.
- **DB recovery before init** ↔ Database.
- **First-run wizard** ↔ Configuration & Identity + UI.

### §0.4 ما لا تَملِكه Lifecycle (Cross-Layer Awareness)
- **R5-4 heartbeat** = Communication (scheduler→rpc_app).
- **3-role schema (R4-13)** = Configuration & Identity (app_config).
- **F-001 / F-6 lock ordering** = cross-cutting (write_lock).

## §0.5 — Scope Clarification

### §0.5.1 ماذا تَعمَل Lifecycle
- تُنَسِّق boot — ضَمان dependencies مُحتَرَمَة.
- تُنَسِّق shutdown — ضَمان cleanup ordered.
- تُدير process identity — single-instance + role detection.
- تُمَرِّر signals — SIGINT/SIGTERM/atexit.
- تُتيح main loop — check_queue tick + event dispatch.
- تُحَفِّز daily reset — main-thread + dual paths.

### §0.5.2 ماذا لا تَعمَل Lifecycle
- ❌ لا تَعرِف business logic (logic.py = Business Logic).
- ❌ لا تَعرِف UI rendering (MainWindow = UI).
- ❌ لا تَعرِف DB schema (cases_db = Database).
- ❌ لا تَعرِف transport details (rpc_app = Communication).
- ❌ لا تَعرِف scheduling internals (scheduler = Services).
- ❌ لا تُطَبِّق business rules.
- ❌ لا تَعرِض data للمُستَخدِم.

### §0.5.3 الحَدّ الفاصِل
Lifecycle = **orchestration entry point** + **process-level concerns**. كل ما عَدا ذلك = layer مُحَدَّد.

## §1 — Reading Note (لمن يَقرأ هذا التَقرير لأول مَرَّة)

### §1.1 السُيَّاق
Lifecycle layer = **النِقطة العُليا في dependency hierarchy**. main.py = entry point — يَستهلِك كل الطبقات الأخرى.

### §1.2 لِم Lifecycle مُهِمَّة جداً
- لو boot ordering يَنكَسِر → app لا تُقلِع.
- لو shutdown ordering يَنكَسِر → DB corruption / data loss.
- لو single-instance fails → race conditions على files/DB.
- لو signal handling fails → لا graceful shutdown.
- لو daily reset fails → user يَفقِد notifications.

### §1.3 الطُرُق الـ 3 (Modes)
1. **Solo mode**: standalone — local DB، لا server، لا client.
2. **Server mode**: server + local UI — يُقَدِّم API لـ clients.
3. **Client mode**: connects to remote server — لا local DB schema.

### §1.4 main.py = monolithic 3,014 lines
هَذا debt تاريخي. boot logic، shutdown logic، main loop، daily reset، single-instance lock، signal handlers، _RootWindow class — كُلّها في ملف واحد.

### §1.5 الـ Markers
50+ marker تاريخي (MAIN-01 إلى MAIN-16، F-NN، LCH-NN، TRY-NN، إلخ). كل marker = bug fix أو invariant. لا تُلغي أي marker بدون فهم سَبَبه.

### §1.6 ترتيب القِراءَة
1. هذا التَقرير (16) — overview شامل.
2. `01_overview.md` — overview موسع.
3. `11_invariants_and_contracts.md` — قواعد لا قابلة للتَفاوض.
4. `02_main_entry_point.md` — main.py تَفصيلاً.
5. `13_known_issues_fixed.md` — 50+ marker history.
6. `14_strengths.md` — ما يَجِب أن يَنتقل.
7. `15_weaknesses.md` — ما لا يَنتقل بشكله الحالي.

## §2 — Invariants (لا قابلة للتَفاوض في future)

### §2.1 H-01 — _shutting_down one-way latch
```
Once True، forever True.
لا reset to False ever.
```

### §2.2 F-12 — Main-thread atomic_reset
```
cases_db.atomic_reset_notified() → main thread فقط.
لا scheduler thread.
لا background worker.
```

### §2.3 F-018 — Python signal bridge
```
Qt event loop running على Windows → Python signal delivery يَتَطَلَّب bridge timer (500ms no-op).
```

### §2.4 MAIN-13 — atexit safety net
```
كل sys.exit() path → atexit hook يُكمل cleanup.
لا lock leakage حتى مع abrupt exits.
```

### §2.5 MAIN-04 — Stale-lock takeover
```
PID dead → next instance يَستحوذ.
لا تَفترض lock holder alive.
```

### §2.6 R5-6 — Graceful drain
```
should_exit → monitor connections_count → write_lock probe → force_exit.
لا short-circuit.
```

### §2.7 SRV-08 — Server cleanup ordering
```
drain → unsubscribe → unfreeze → release.
لا inverse.
```

### §2.8 G-10 — Import worker stop ordering
```
signal_import_cancel + wait_for_import_idle → close_all.
لا close_all قَبل wait.
```

### §2.9 F-002 — Server startup validation
```
5s wait + worker exception capture + thread alive check.
لا LAN advertise قَبل bind.
```

### §2.10 F-022 — Backoff reset on new day
```
Daily reset backoff state persists same day.
New day → reset index to 0.
```

### §2.11 MAIN-08 — Daily reset give-up sentinel
```
15 failures → set sentinel → stop retrying.
```

### §2.12 Recovery before initialize
```
database.check_recovery_needed() → restore_from_backup() → database.initialize().
لا initialize قَبل recovery check.
```

### §2.13 Sentry early init (R9-4)
```
Sentry initialize في step 2 (قَبل أي boot logic).
exceptions في boot mَلتَقَطَة.
```

### §2.14 R3-4 — First-run wizard flow
```
Missing config → wizard → restart-or-cancel paths.
MAIN-12 cancel → clean exit.
```

### §2.15 R4-13 — 3-role schema
```
Enum — solo، server، client.
لا free-text.
```

### §2.16 F-26 — Plaintext refuse
```
Non-loopback HTTP → refuse unless tls_required: false.
```

### §2.17 SRV-TLS-RACE — actual_bind_host
```
TLS auto-gen → pass actual_bind_host explicitly.
```

### §2.18 LCH-02 — Thread join check
```
thread.join(timeout=2.0) + WARNING لو is_alive().
```

### §2.19 LCH-03 — Release failure WARNING
```
PID unlink failure → WARNING (not DEBUG).
```

### §2.20 TRY-01 — Tray cleanup pre-hide (7-step)
```
set _quitting → disconnect signals → stop blink timers → hide → setVisible(False) → setIcon(QIcon()) → processEvents.
```

### §2.21 PERF-01 — Bounded stale drain
```
50/200 cap.
لا main-thread blocking.
```

### §2.22 CR-03 — Bounded notification queue
```
1000 cap — drop oldest.
```

### §2.23 F-046 — Unsubscribe before release
```
PID lock release → بَعد unsubscribe.
لا inverse.
```

### §2.24 R6-13 — DB init error visibility
```
DB broken → 503 على /health.
لا silent.
```

### §2.25 MAIN-01 — BASE_DIR + %TEMP% fallback
```
BASE_DIR not writable → %TEMP% fallback.
fail-loud لو الاثنين فَشِلا.
```

## §3 — Behavior vs Implementation

### §3.1 Behaviors المَطلوبَة (must preserve)
- **Single-instance enforcement** — لا 2 instances سَوياً.
- **Show-signal IPC** — second instance يَرفع نافذة الأولى.
- **Stale-lock recovery** — crashed instance لا تَمنع next start.
- **21-step boot ordering** — dependencies مُحتَرَمَة.
- **13-step shutdown ordering** — cleanup ordered.
- **Daily reset trigger** — main-thread، dual paths.
- **Signal delivery** — SIGINT/SIGTERM → graceful shutdown.
- **atexit safety net** — كل exit path مُغَطّى.
- **First-run wizard flow** — restart-or-cancel.
- **Role-aware boot** — client/server/solo modes.

### §3.2 Implementation Details التي لا تَنتقِل
- ❌ msvcrt.locking (Windows-specific).
- ❌ 500ms no-op QTimer (F-018 — Python+Qt artifact).
- ❌ `_app` module-level global container.
- ❌ Manual 21-step ordering (declarative أفضل).
- ❌ Manual 13-step ordering (reactive teardown أفضل).
- ❌ sys.modules monkey-patch (M-14).
- ❌ Late-wizard restart workaround (MAIN-11).
- ❌ Hardcoded magic numbers (timers).
- ❌ _RootWindow class within main.py.

### §3.3 الحَدّ الفاصِل
**Behaviors** = ما يَفعَل النِظام (functional contract).
**Implementation** = كيف يَفعَله (technique).
**Future** = نَفس الـ behaviors بـ implementation أفضل.

## §4 — Anti-Patterns (لا تَنقُل إلى future)

### §4.1 main.py monolithic
3,014 سطر = boot + shutdown + main loop + signals + locks + daily reset + _RootWindow + role detect. **قَسِّم إلى subpackage**.

### §4.2 Module-level globals
`_app` (~25 attrs)، `_server`، `_thread`، `_pid_lock_handle`، `_shutting_down`. **استخدم AppContext أو DI container**.

### §4.3 Direct UI imports من main
main.py → MainWindow، DetailWindow، FirstRunDialog، dialog_service. **decouple via abstraction**.

### §4.4 Direct service imports من main
main.py → scheduler، tray، notifier، api_client، launcher. **decouple via service registry**.

### §4.5 sys.modules monkey-patch (M-14)
api_client → client OR server stub via sys.modules manipulation. **استخدم explicit factory**.

### §4.6 Late-wizard restart workaround (MAIN-11)
env var + sys.exit + relaunch. **حذف الـ aliases نَهائياً → restart غير مَطلوب**.

### §4.7 Manual ordering (boot + shutdown)
21-step + 13-step مَفروضَة manual. **declarative DAG**.

### §4.8 atexit duplication
cleanup logic مُكَرَّر في multiple paths. **single cleanup function + atexit register**.

### §4.9 Marker naming chaos
MAIN-NN، F-NN، R-NN، TRY-NN، إلخ. **توحيد convention**.

### §4.10 Hardcoded timer intervals
500ms، 5s، 300s، [60,120,240,600]. **config + tuning**.

### §4.11 _RootWindow within main
custom QMainWindow class مَدفون في 3,014-line main. **انقُلها إلى ui/lifecycle/_root_window.py**.

### §4.12 Tray ↔ main bidirectional callbacks
tray menu callbacks call main.py functions. **استخدم event bus**.

### §4.13 Cross-platform conditionals (msvcrt + fcntl)
launcher.py لو cross-platform support أُريد. **استخدم portable filelock library**.

## §5 — Trade-offs (قَرارات pragmatic)

### §5.1 In-process uvicorn thread vs separate process
**اخترنا**: in-process thread.
**Pro**: write_lock effective (cross-thread).
**Con**: process crash يَأخُذ server.
**في future**: ابقَ in-process (write_lock guarantee).

### §5.2 Manual ordering vs DAG
**اخترنا في current**: manual.
**Pro**: simple to reason about.
**Con**: easy to break ordering.
**في future**: declarative DAG.

### §5.3 atexit safety net vs explicit cleanup
**اخترنا**: both — atexit + explicit في _quit_app.
**Pro**: defense-in-depth.
**Con**: duplication.
**في future**: single cleanup + atexit register.

### §5.4 Windows-only vs cross-platform
**اخترنا**: Windows-only.
**Pro**: msvcrt.locking سَلِس.
**Con**: لا Linux/macOS.
**في future**: قَرار حَسب user demand.

### §5.5 Signal handling: Python + Qt
**اخترنا**: F-018 bridge timer.
**Pro**: Python signals تَعمَل تحت Qt.
**Con**: 500ms timer always running.
**في future**: native QSignalEvent (لو متوفر).

### §5.6 Daily reset main-thread (F-12)
**اخترنا**: main-thread فقط.
**Pro**: SQLite + UI safe.
**Con**: long reset blocks UI tick.
**في future**: dispatch to main thread + progress UI.

### §5.7 _shutting_down one-way latch
**اخترنا**: one-way، never reset.
**Pro**: لا re-entrancy.
**Con**: لا re-boot في same process.
**في future**: ابقَ — full restart دائماً.

### §5.8 PID lock authoritative (F-06)
**اخترنا**: OS lock، PID content advisory.
**Pro**: TOCTOU safe.
**Con**: cross-platform conditionals.
**في future**: ابقَ — OS lock authoritative.

### §5.9 Tray cleanup 7-step (TRY-01)
**اخترنا**: 7 steps.
**Pro**: لا ghost icons على Windows.
**Con**: مُعَقَّد.
**في future**: ابقَ — Windows requirement.

### §5.10 Backup worker wait blocks shutdown
**اخترنا**: wait.
**Pro**: لا partial backups.
**Con**: long quit time.
**في future**: ابقَ — atomicity أهَم.

## §6 — Bugs المَعروفَة (من 12_known_issues_active.md)

### §6.1 KNOWN LIMITATIONs (مَقبولة مع tripwires)
- LCH-LIM-01: atexit guarantee on os._exit() — tripwire: MAIN-04 stale-lock takeover.
- LCH-LIM-02: Windows-only — لا cross-platform support.
- LCH-LIM-03: Late-wizard env var dependency.
- LCH-LIM-04: MAIN-08 give-up sentinel persistence.
- LCH-LIM-05: F-018 bridge timer cost.
- LCH-LIM-06: main.py 3,014 lines monolithic.
- LCH-LIM-07: `_app` global container coupling.
- LCH-LIM-08: Manual 21-step boot ordering.
- LCH-LIM-09: Manual 13-step shutdown ordering.
- LCH-LIM-10: _shutting_down latch lifecycle.

### §6.2 Issues المَفتوحَة (يَجِب حَل في future)
- ISSUE-LCH-01: main.py refactor.
- ISSUE-LCH-02: late-wizard restart removal.
- ISSUE-LCH-03: signal handling cross-platform.
- ISSUE-LCH-04: `_app` global refactor.
- ISSUE-LCH-05: manual ordering → declarative.
- ISSUE-LCH-06: service mode (Windows service).
- ISSUE-LCH-07: telemetry للـ stages.
- ISSUE-LCH-08: atexit duplication.

### §6.3 Cross-Layer Issues
- CLI-LCH-01: Lifecycle ↔ Database recovery fallback.
- CLI-LCH-02: launcher.py shared ownership.
- CLI-LCH-03: R5-4 heartbeat ownership.
- CLI-LCH-04: MainWindow direct import.
- CLI-LCH-05: write_lock drain cross-cutting.

## §7 — Acid Test (هل أنجَزنا الهَدَف؟)

### §7.1 السؤال
هل future يَستَطيع reproduce سُلوك current بدون قِراءَة code؟

### §7.2 الاختبار
لو قُلنا لـ developer جَديد: "ابنِ Lifecycle layer من الصِفر، مُسَتَخدِماً فقط هذه الـ 16 تَقرير"، هل يُمكِنه؟

### §7.3 الإجابَة
**نَعَم، إذا تَوَفَّرَت**:
- §0 Ownership (يَعرف ما يَملِك).
- §0.5 Scope (يَعرف الحُدود).
- §2 Invariants (لا قابلة للتَفاوض).
- §3 Behavior vs Implementation (يَعرف ما يَنتقل).
- §4 Anti-patterns (يَعرف ما لا يَنقُل).
- §5 Trade-offs (يَفهَم القَرارات).
- §6 Bugs (يَتَجَنَّب الفِخاخ المَعروفَة).
- 13_known_issues_fixed.md (50+ marker — مَخزون تاريخي).

### §7.4 ما قد يُفقَد
- Implementation details (msvcrt vs fcntl، 500ms timer، Qt event loop interaction).
- هذا OK — implementation تَنتَقِل بشكل مُختَلِف.

### §7.5 الحُكم
**[مغلق مبدئيًا]** — current Lifecycle layer documented في 16 reports. الـ behaviors والـ invariants مُحَدَّدة، الـ anti-patterns مُحَدَّدة، الـ trade-offs مُسَجَّلَة.

## §8 — Closure Note (الخُلاصة الحَتمية)

### §8.1 ما يَجِب أن يَنتقل سلوكياً (Must Preserve)
1. **Single-instance enforcement** + show-signal IPC.
2. **Stale-lock takeover** (MAIN-04).
3. **21-step boot ordering** (dependencies مُحتَرَمَة).
4. **13-step shutdown ordering** (G-10 + R5-6 + SRV-08).
5. **_shutting_down one-way latch** (H-01).
6. **F-12 main-thread daily reset**.
7. **F-018 signal bridge** (Windows-only، أو native equivalent).
8. **MAIN-13 atexit safety net**.
9. **Recovery before DB initialize**.
10. **Sentry early init** (R9-4).
11. **First-run wizard flow** (R3-4).
12. **3-role schema** (R4-13).
13. **Daily reset dual triggers** (F-02).
14. **Backoff schedule + give-up** (MAIN-08 + F-022).
15. **F-26 plaintext refuse**.
16. **F-002 server startup validation**.
17. **R5-6 graceful drain**.
18. **SRV-08 cleanup ordering**.
19. **F-046 unsubscribe before release**.
20. **TRY-01 tray cleanup pre-hide**.

### §8.2 ما لا يَنتقل بشكله الحالي (Must Refactor)
1. **3,014-line main.py monolithic** → split into lifecycle/ subpackage.
2. **`_app` global container** → AppContext class أو DI.
3. **Manual 21-step ordering** → declarative DAG.
4. **Manual 13-step ordering** → reactive teardown.
5. **sys.modules monkey-patch** → explicit factory.
6. **Late-wizard restart workaround** → remove aliases entirely.
7. **Direct UI imports** → abstraction layer.
8. **Direct service imports** → service registry.
9. **_RootWindow within main** → ui/lifecycle/.
10. **atexit duplication** → single cleanup function.
11. **Hardcoded magic numbers** → config.
12. **Marker naming chaos** → toughened convention.
13. **Tray ↔ main bidirectional** → event bus.

### §8.3 ما هو غير مَحسوم (Open Decisions)
1. **launcher.py ownership** — Lifecycle (process) أم Communication (transport)?
2. **Cross-platform support** — Linux/macOS؟
3. **Service mode** — Windows service installation؟
4. **DI container vs AppContext** — أيهُما أفضل؟
5. **Reactive vs imperative shutdown** — Future framework؟
6. **Boot splash + shutdown progress UI** — UX requirement؟
7. **First-run wizard** — modal dialog vs cloud onboarding؟
8. **Daily reset trigger** — timer vs cron vs event؟

### §8.4 الـ Markers الأَساسية (50+)

#### §8.4.1 Lifecycle-owned markers
MAIN-01, MAIN-02, MAIN-03, MAIN-04, MAIN-05, MAIN-06, MAIN-07, MAIN-08, MAIN-10, MAIN-11, MAIN-12, MAIN-13, MAIN-14, MAIN-15, MAIN-16, F-001, F-002, F-018, F-019, F-020, F-021, F-022, F-12, F-006, F-008, F-009, F-02, F-046, F-26, F-06, R3-4, R4-13, R5-5, R5-6, R6-13, R9-4, SRV-08, SRV-TLS-RACE, LCH-02, LCH-03, TRY-01, HI-6, F-07 R3, F-16, Batch 03, Batch 04, Batch 06, Batch 09, G-10, H-01, CR-03, CR-04, PERF-01, CF-1, P2 F-11, M-01, M-14, M-20, SHOW-SPY, DIAG-HTTPS, F-003, F-016, Patch 1 #19, Issue 012.

### §8.5 الـ Anti-Patterns (لا تَنقُل)

1. main.py 3,014-line monolithic.
2. `_app` module-level globals (~25 attrs).
3. Direct UI imports from main.
4. Direct service imports from main.
5. Manual 21-step boot ordering.
6. Manual 13-step shutdown ordering.
7. sys.modules monkey-patch.
8. Late-wizard restart workaround.
9. atexit safety net duplication.
10. Hardcoded timer intervals (magic numbers).
11. _RootWindow class within main.py.
12. Tray ↔ main bidirectional callbacks.
13. Marker naming chaos.

### §8.6 Gaps المُتَبَقِّيَة

#### §8.6.1 Documentation gaps
- لا dependency diagram للـ boot.
- لا state machine للـ _shutting_down.
- لا checklist لإضافة boot/shutdown step.
- atexit interaction مع Qt destruction غير-مُوَضَّحة.
- Late-wizard rationale غير-مُوَثَّق.

#### §8.6.2 Testing gaps
- لا integration test للـ full boot.
- لا integration test للـ full shutdown.
- لا test للـ daily_reset retry/give-up.
- لا test للـ stale-lock takeover.
- لا test للـ late-wizard restart loop.
- لا test للـ signal handler delivery.
- لا test للـ check_queue main loop.

### §8.7 الحُكم النِهائي

**Status**: [مغلق مبدئيًا]

**Justification**:
- 16 تَقارير تُغَطّي ownership، scope، behaviors، invariants، contracts، consumers، boundary violations، active issues، fixed issues، strengths، weaknesses.
- 25 invariants لا قابلة للتَفاوض موَثَّقَة.
- 50+ marker تاريخي جُرِدَت.
- 13 anti-patterns مُحَدَّدَة.
- 8 open decisions مُحَدَّدَة.
- Acid test ✅ — future يُمكِنه reproduce.

**Caveats**:
- المَلكية المُشْتَرَكة لـ launcher.py تَحتاج قَرار في future planning.
- Cross-platform decision غير-مَحسوم.
- main.py refactor strategy غير-مُحَدَّد (split-by-concern vs DI container vs framework).

**Next layer**: لا تَنتَقِل بدون user confirmation.

---

**هذا التَقرير = the Closure Note للـ Lifecycle layer current.**
**لو قَرَأت هذا فقط، فقد فَهِمت 90% مما يُهِم.**
