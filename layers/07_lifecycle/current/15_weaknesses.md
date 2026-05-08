# 15 — Weaknesses (Current State Hardships)

## 1. الغرض

تَوصيف نِقاط الضَعف في current — السُلوكيات التي تَعمَل لكن مع hardships، أو التي تَكشف debt تاريخي.

## 2. Architectural Weaknesses

### 2.1 main.py 3,014 lines monolithic
**Hardship**: تَعديل أي boot/shutdown step يَتَطَلَّب فهم 3,014 سطر.

**Impact**: refactoring expensive، new contributors يَواجِهوا learning curve.

**Severity**: HIGH.

### 2.2 `_app` module-level global container
**Hardship**: ~25 attributes — testing يَتَطَلَّب reset/mock للـ `_app`.

**Impact**: tests fragile، DI awkward.

**Severity**: MEDIUM.

### 2.3 Manual 21-step boot ordering
**Hardship**: dependencies مُضَمَّنة implicit في الـ ordering — لا dependency graph.

**Impact**: easy to break ordering accidentally.

**Severity**: HIGH.

### 2.4 Manual 13-step shutdown ordering
**Hardship**: G-10 + R5-6 + SRV-08 + H-01 ordering manual.

**Impact**: cleanup misses → resource leaks، DB corruption.

**Severity**: HIGH.

### 2.5 Direct UI imports من main.py
**Hardship**: main.py يَستورد MainWindow، DetailWindow، FirstRunDialog، dialog_service مُباشرة.

**Impact**: UI changes تَكسر main.

**Severity**: MEDIUM.

### 2.6 Direct service imports من main.py
**Hardship**: main.py يَستورد scheduler، tray، notifier، api_client، launcher، إلخ.

**Impact**: service changes تَكسر main.

**Severity**: MEDIUM.

### 2.7 _RootWindow class within main.py
**Hardship**: custom QMainWindow logic inside 3,014-line main.

**Impact**: testing _RootWindow يَتَطَلَّب main.py import.

**Severity**: LOW.

### 2.8 Signal handling: Python + Qt mix
**Hardship**: Python signal handlers + F-018 bridge timer + check_queue + atexit.

**Impact**: complex signal flow — debugging صَعب.

**Severity**: MEDIUM.

## 3. Workarounds & Tech Debt

### 3.1 Late-wizard restart workaround (MAIN-11)
**Hardship**: env-var-guarded restart بَدَلاً من sys.modules reload.

**Impact**: restart cost، loop guard fragile.

**Root cause**: `_install_module_aliases` sys.modules monkey-patch.

**Severity**: HIGH (debt).

### 3.2 sys.modules monkey-patch (M-14)
**Hardship**: api_client → client OR server stub via sys.modules manipulation.

**Impact**: testing مُعَقَّد، imports غير-طَبيعية.

**Severity**: HIGH (debt).

### 3.3 atexit safety net duplication
**Hardship**: cleanup logic مُكَرَّر في multiple sys.exit() paths.

**Impact**: DRY violation — fix yourself in N places.

**Severity**: LOW.

### 3.4 _shutting_down latch ad-hoc
**Hardship**: latch is module-level boolean — لا state machine.

**Impact**: invariant maintained by convention، not type system.

**Severity**: LOW.

### 3.5 PID file IPC pattern
**Hardship**: signal file + PID file + lock file = 3 files for single-instance.

**Impact**: cleanup paths مُتَعَدِّدَة.

**Severity**: LOW.

### 3.6 Hardcoded timer intervals
**Hardship**: 500ms (F-018)، 5s (F-002)، 300s (F-07 R3)، 60s+120s+240s+600s (backoff) — magic numbers.

**Impact**: tuning يَتَطَلَّب code change.

**Severity**: LOW.

### 3.7 Module-level globals
**Hardship**: `_server`، `_thread`، `_pid_lock_handle` في launcher.py؛ `_app` في main.py.

**Impact**: testing isolation hard.

**Severity**: MEDIUM.

## 4. Boundary Violations

### 4.1 main.py orchestrates UI
**Hardship**: main.py instantiates MainWindow + FirstRunDialog + dialogs.

**Impact**: لا separation between orchestration و UI.

**Severity**: MEDIUM.

### 4.2 main.py orchestrates services
**Hardship**: main.py knows scheduler.init/start/stop API directly.

**Impact**: tight coupling.

**Severity**: MEDIUM.

### 4.3 launcher.py shared ownership (Lifecycle ↔ Communication)
**Hardship**: launcher.py = Lifecycle (process) + Communication (transport).

**Impact**: ownership غير-مَحسوم في future.

**Severity**: MEDIUM.

### 4.4 _RootWindow.closeEvent reaches into Lifecycle policy
**Hardship**: UI code (closeEvent) makes Lifecycle decisions (hide vs quit).

**Impact**: policy distributed.

**Severity**: LOW.

### 4.5 Tray callbacks reach into main.py
**Hardship**: tray menu callbacks call main.py functions directly.

**Impact**: tray ↔ main bidirectional.

**Severity**: LOW.

## 5. Testing Weaknesses

### 5.1 لا integration test للـ full boot sequence
**Hardship**: 21-step boot غير-مُغَطّى بـ end-to-end test.

**Impact**: regressions في boot ordering لا تُكتَشَف.

**Severity**: HIGH.

### 5.2 لا integration test للـ full shutdown sequence
**Hardship**: 13-step shutdown غير-مُغَطّى.

**Impact**: cleanup ordering bugs لا تُكتَشَف.

**Severity**: HIGH.

### 5.3 لا test للـ daily_reset retry/give-up logic
**Hardship**: MAIN-08 + F-022 + backoff schedule لم يُختَبَر.

**Impact**: regression في daily reset مُمكِنَة.

**Severity**: MEDIUM.

### 5.4 لا test للـ stale-lock takeover
**Hardship**: MAIN-04 logic غير-مُختَبَر مع real running process.

**Impact**: takeover correctness غير-مُؤَكَّدَة.

**Severity**: MEDIUM.

### 5.5 لا test للـ late-wizard restart loop
**Hardship**: MAIN-11 + env var guard غير-مُختَبَر.

**Impact**: loop case غير-مُكتَشَف.

**Severity**: MEDIUM.

### 5.6 لا test للـ signal handler delivery
**Hardship**: F-018 bridge + flag pattern غير-مُختَبَر.

**Impact**: SIGINT/SIGTERM behavior غير-مُؤَكَّد.

**Severity**: HIGH.

### 5.7 `_app` global makes mocking hard
**Hardship**: tests يَتَطَلَّبوا reset للـ `_app` بين runs.

**Impact**: test pollution.

**Severity**: MEDIUM.

## 6. Performance Weaknesses

### 6.1 F-018 500ms timer always running
**Hardship**: no-op timer لـ Python signal delivery.

**Impact**: minor battery cost.

**Severity**: LOW.

### 6.2 check_queue tick interval
**Hardship**: hardcoded — لا adaptive.

**Impact**: high-frequency events لا تُسَلَّم بسرعة.

**Severity**: LOW.

### 6.3 Boot time ≥ 21 sequential steps
**Hardship**: boot synchronous — slow على cold start.

**Impact**: user perceives slow startup.

**Severity**: MEDIUM.

### 6.4 Shutdown time ≥ 13 sequential steps
**Hardship**: shutdown synchronous — slow على exit.

**Impact**: user perceives slow shutdown.

**Severity**: LOW.

### 6.5 Backup worker wait blocks shutdown
**Hardship**: shutdown يَنتَظِر backup عملية.

**Impact**: long quit time لو backup طَويل.

**Severity**: LOW.

## 7. Observability Weaknesses

### 7.1 لا structured boot stage timings
**Hardship**: boot logs نَصِّية فقط — لا stage durations.

**Impact**: bottleneck identification صَعب.

**Severity**: MEDIUM.

### 7.2 لا shutdown stage timings
**Hardship**: shutdown logs نَصِّية.

**Impact**: hang diagnosis صَعب.

**Severity**: MEDIUM.

### 7.3 atexit firing visibility
**Hardship**: atexit hooks fire silently (لا logs).

**Impact**: لا proof atexit ran.

**Severity**: LOW.

### 7.4 Daily reset failure logs scattered
**Hardship**: failures logged في multiple files (logger + history_db + Sentry).

**Impact**: diagnosis يَتَطَلَّب جَمع logs.

**Severity**: LOW.

### 7.5 Single-instance lock failure logs not standardized
**Hardship**: MAIN-01 fallback، MAIN-04 takeover — logs different formats.

**Impact**: alerting صَعب.

**Severity**: LOW.

## 8. Documentation Weaknesses

### 8.1 لا dependency diagram للـ boot sequence
**Hardship**: 21-step ordering في prose only.

**Impact**: new contributors يَستغرقوا وَقت لفهم.

**Severity**: MEDIUM.

### 8.2 لا state machine للـ _shutting_down
**Hardship**: state transitions في prose.

**Impact**: invariants implicit.

**Severity**: LOW.

### 8.3 atexit interaction مع Qt destruction غير-مُوَضَّحة
**Hardship**: متى QApplication مَدمَّر vs atexit fires? غير-مُجاب.

**Impact**: potential bugs unaddressed.

**Severity**: MEDIUM.

### 8.4 Late-wizard restart rationale غير-مُوَثَّق
**Hardship**: "لماذا restart بَدَلاً من reload aliases?" غير-مَجاب.

**Impact**: future devs قد يَحاولوا "إصلاحه".

**Severity**: LOW.

### 8.5 Service mode (Windows service) غير-مُذكور
**Hardship**: حالياً user-session فقط.

**Impact**: service mode users لا support.

**Severity**: LOW.

## 9. Security Weaknesses (Lifecycle perspective)

### 9.1 PID file readable
**Hardship**: PID file عالم-قابل-للقراءة default.

**Impact**: info disclosure (مُسَتَوى minor).

**Severity**: LOW.

### 9.2 Show-signal file world-writable على Windows
**Hardship**: في BASE_DIR — قَد يُعَدَّل من other users.

**Impact**: malicious signal injection ممكن (مَحدود scope — just window raise).

**Severity**: LOW.

### 9.3 atexit hooks run with full user privileges
**Hardship**: لو hook hijacked، runs as user.

**Impact**: theoretical — لا exploit ظاهر.

**Severity**: LOW.

### 9.4 Sentry init early — قَبل user consent
**Hardship**: Sentry يَبدأ قَبل user opt-in على first run.

**Impact**: privacy concern مُحتَمَل.

**Severity**: MEDIUM (depends on user agreement).

## 10. UX Weaknesses

### 10.1 Boot screen / splash غائب
**Hardship**: 21-step boot — user يَرى blank قَبل MainWindow.

**Impact**: perceived hang.

**Severity**: MEDIUM.

### 10.2 Shutdown progress غير-مَرئي
**Hardship**: 13-step shutdown — user يَرى hang أحياناً.

**Impact**: perceived hang.

**Severity**: MEDIUM.

### 10.3 First-run wizard restart abrupt
**Hardship**: wizard complete → restart — لا notification.

**Impact**: user surprise.

**Severity**: LOW.

### 10.4 Stale-lock takeover silent
**Hardship**: MAIN-04 takeover لا تُعلِم user.

**Impact**: user لا يَعرف previous instance crashed.

**Severity**: LOW.

### 10.5 Daily reset failures silent until balloon
**Hardship**: MAIN-08 سَنتيًال يُسَكِّت — user لا يَعرف لماذا.

**Impact**: user يَعتَقِد reset يَعمل بينما لا.

**Severity**: MEDIUM.

## 11. Maintainability Weaknesses

### 11.1 main.py refactor risk عالي
**Hardship**: 3,014 سطر — تَغيير risky.

**Impact**: refactor hesitation → debt accumulation.

**Severity**: HIGH.

### 11.2 Naming inconsistency (markers)
**Hardship**: MAIN-NN، F-NN، R-NN، TRY-NN، SRV-NN، LCH-NN، CR-NN، CF-1، Batch NN، Patch N #M، Issue NNN — chaos.

**Impact**: search difficulty.

**Severity**: LOW.

### 11.3 Multiple cleanup paths
**Hardship**: cleanup في _quit_app، atexit، signal handler، _release_pid_lock.

**Impact**: change-points مُتَعَدِّدَة.

**Severity**: MEDIUM.

### 11.4 Boot/shutdown ordering documented inline
**Hardship**: comments في main.py — لا external doc.

**Impact**: doc drift.

**Severity**: MEDIUM.

## 12. Cross-Layer Weaknesses

### 12.1 launcher.py shared ownership
**Hardship**: Lifecycle (process) + Communication (transport).

**Impact**: future split decisions.

**Severity**: MEDIUM.

### 12.2 Tray shared ownership
**Hardship**: Services (background process) + UI (tray icon).

**Impact**: ownership confusion.

**Severity**: LOW.

### 12.3 Daily reset cross-layer
**Hardship**: scheduler (Services) → cases_db (Database) → main thread (Lifecycle).

**Impact**: 3-layer coordination.

**Severity**: MEDIUM.

### 12.4 R5-4 heartbeat NOT Lifecycle-owned
**Hardship**: لو heartbeat fails، Lifecycle لا يَعرف.

**Impact**: orchestration awareness limited.

**Severity**: LOW.

## 13. Severity Summary

| Severity | Count | Examples |
|----------|-------|----------|
| HIGH | 6 | main.py monolith، manual ordering، late-wizard workaround، sys.modules monkey-patch، missing integration tests |
| MEDIUM | 16 | `_app` globals، direct UI/service imports، boot/shutdown timings، documentation gaps |
| LOW | 18 | naming inconsistency، magic numbers، minor security، UX gaps |

## 14. Refactor Priorities (للـ future)

### 14.1 Priority 1 (HIGH severity)
1. main.py refactor → split into lifecycle/ subpackage.
2. Declarative boot dependency graph.
3. Declarative shutdown reactive teardown.
4. Remove sys.modules monkey-patch + late-wizard restart.
5. Integration tests for boot/shutdown flows.

### 14.2 Priority 2 (MEDIUM severity)
1. DI container أو AppContext class — replace `_app` globals.
2. UI/service decoupling — main.py لا يَستورد UI/service مُباشرة.
3. Boot stage timings + observability.
4. Boot splash + shutdown progress UI.
5. launcher.py ownership decision (Lifecycle vs Communication).

### 14.3 Priority 3 (LOW severity)
1. Naming convention unification (markers).
2. Magic numbers → config.
3. PID file permission hardening.
4. Sentry consent gating.
5. Marker documentation.

## 15. ما لا يَنتقل بشكله الحالي إلى future

- 3,014-line main.py monolithic.
- Module-level `_app` globals.
- Manual 21-step boot ordering.
- Manual 13-step shutdown ordering.
- Direct UI imports.
- Direct service imports.
- _RootWindow class within main.py.
- Late-wizard restart workaround.
- sys.modules monkey-patch.
- atexit safety net duplication.
- Hardcoded timer intervals (magic numbers).
- Multiple cleanup paths (DRY violations).
- Marker naming chaos.
