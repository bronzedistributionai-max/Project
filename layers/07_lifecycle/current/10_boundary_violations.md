# 10 — Boundary Violations (Lifecycle)

## 1. الغرض

تَجميع كل كسور الحدود التي تَخص Lifecycle.

## 2. الفكرة الأساسية

`IDEA.md` + `00_INITIAL_LAYER_MAP.md` يُحَدِّدان Lifecycle كـ:
> "تنسّق الإقلاع والإغلاق وإدارة العملية."
> "ما لا تفعله: تخزين بيانات الأعمال، عرض، تطبيق قواعد العمل، أو الاتصال بالشبكة خارج التنسيق الأولي."

الواقع الحالي يُخالف في عدة نقاط — لكن most violations هي **acceptable orchestration coupling** (Lifecycle is by nature an orchestrator).

## 3. الكسور المُكتَشَفة

### 3.1 main.py imports من ALL layers

**الموقع**: `main.py` boot + shutdown flows.

**الكسر**: Lifecycle imports من Configuration، Communication، Services، DB، UI، BL.

**الأثر**:
- Lifecycle = orchestrator → coupling مع كل الـ layers مَطلوب.
- لا way to test main.py في isolation.

**الحالة في future**: acceptable لـ orchestration role، لكن DI / framework-managed lifecycle قد يَخفف.

### 3.2 main.py manages UI directly

**الموقع**: `main.py` UI handling.

**الكسر**: 
- Creates `QApplication`.
- Creates `_RootWindow` (custom QMainWindow).
- Creates `MainWindow`.
- Shows `FirstRunDialog`، `SettingsWindow`، `DetailWindow`.
- Loads theme via `load_theme_qss()`.
- Manages dialog_service.

**الأثر**: 
- Lifecycle ↔ UI coupling عالي.
- لو UI framework يَتَغَيَّر → main.py يَنكسر.

**الحالة في future**: مرشح للحسم. UI orchestration قد يُفْصَل عن Lifecycle.

### 3.3 _RootWindow custom QMainWindow في main.py

**الموقع**: `main.py` _RootWindow class.

**الكسر**: 
- Subclass of QMainWindow في entry point file.
- closeEvent override (Batch 09) — minimize-to-tray policy.
- Cross-cutting مع tray availability flag.

**الأثر**: UI logic mixed مع orchestration.

**الحالة في future**: مرشح. UI policy (minimize-to-tray) قد يُنقَل لـ UI layer.

### 3.4 Late-wizard restart workaround (MAIN-11)

**الموقع**: `main.py:397-544` `_trigger_restart_with_env`.

**الكسر**: 
- Process restart workaround للـ sys.modules monkey-patch ordering.
- Uses QProcess + subprocess.Popen.
- Env var loop guard.

**الأثر**:
- Lifecycle workaround for Communication's monkey-patch design.
- coupling بين Lifecycle و Communication's proxy install pattern.

**الحالة في future**: مرشح للحسم في `future/`. لو monkey-patch يُسْتَبْدَل بـ explicit injection / DI، الـ restart workaround يَختفي.

### 3.5 main.py owns single-instance lock

**الموقع**: `main.py` _acquire/_release_single_instance_lock.

**الكسر**: 
- Windows-specific (msvcrt.locking).
- File-based show-signal IPC.

**الأثر**: 
- main.py مَملوك للـ Lifecycle لكن uses OS-level primitives.
- launcher.py له PID lock مُسْتَقِل (F-06) for server-mode.

**الحالة في future**: acceptable لـ Lifecycle، لكن cross-platform abstraction مَفتوح.

### 3.6 launcher.py shared with Communication

**الموقع**: `server/launcher.py`.

**الكسر**: 
- Lifecycle-owned (server-process boot/shutdown).
- Communication-owned (server bootstrap mechanics، rpc_app integration، tls_cert).

**الأثر**: مَلكية مُشْتَرَكة. single owner مَطلوب في `future/`.

**الحالة في future**: مرشح. Lifecycle vs Communication ownership decision.

### 3.7 tray.py mixed UI / Lifecycle

**الموقع**: `modules/tray.py`.

**الكسر**: 
- UI primitive (QSystemTrayIcon).
- Lifecycle integration (setup على boot، stop على shutdown).

**الأثر**: ownership shared with UI.

**الحالة في future**: مرشح. UI primary، Lifecycle integration secondary.

### 3.8 startup_manager primary Configuration & Identity

**الموقع**: `utils/startup_manager.py`.

**الكسر**: 
- Identity decision (auto-startup).
- mentioned في Lifecycle لـ relation فقط.

**الحالة**: acceptable. ownership = Configuration & Identity.

### 3.9 cutover_verify primary Communication

**الموقع**: `server/cutover_verify.py`.

**الكسر**: 
- R7-3 post-merge audit (Communication).
- Read-only.

**الحالة**: acceptable. ownership = Communication.

### 3.10 main.py manages QApplication lifecycle

**الموقع**: `main.py:2562-2568`.

**الكسر**: 
- QApplication creation + setQuitOnLastWindowClosed.
- qt_app.exec().

**الأثر**: PyQt6 framework coupling.

**الحالة**: acceptable لـ Qt-based desktop app. لكن لو future = web app، يَتَغَيَّر بالكامل.

### 3.11 main.py owns daily reset orchestration

**الموقع**: `main.py:1077-1196` `_daily_reset`.

**الكسر**:
- Knows DB schema (cases_db.atomic_reset_notified).
- Knows BL concept (notification_queue).
- Knows event_bus events (DAILY_RESET_OK، DAILY_RESET_FAILED).

**الأثر**:
- F-12 main-thread invariant requires main.py.
- Cross-layer contract.

**الحالة في future**: مرشح. F-12 enforcement mechanism مَفتوح.

### 3.12 main.py manages Sentry integration

**الموقع**: `main.py:2265-2320` `_maybe_initialize_sentry` + `_global_excepthook`.

**الكسر**: cross-cutting Logging & Diagnostics integration.

**الأثر**: acceptable cross-cutting، لكن coupling عالي.

**الحالة**: ownership shared with Logging & Diagnostics layer (Layer 8).

### 3.13 main.py installs HTTP tracer (DIAG-HTTPS)

**الموقع**: `main.py:2403-2430`.

**الكسر**: 
- Process-wide urllib3 hook.
- Diagnostic only.

**الأثر**: cross-cutting concern. acceptable.

### 3.14 main.py installs SHOW-SPY tracer

**الموقع**: `main.py:2570-2594`.

**الكسر**: Toplevel-widget event filter.

**الأثر**: diagnostic only، gated by env var.

### 3.15 main.py knows Backup worker QThread

**الموقع**: `main.py:1420-1468` `_BackupWorker`.

**الكسر**: 
- Backup logic embedded في main.py.
- M-20 wait + F-021 TOCTOU.

**الأثر**: orchestration mixed مع backup logic.

**الحالة في future**: مرشح. backup orchestration قد يُنقَل لـ Services & Jobs.

### 3.16 main.py knows recovery flow

**الموقع**: `main.py:2797-2857`.

**الكسر**: 
- check_recovery_needed.
- restore_from_backup.
- UI prompt for restore.

**الأثر**: orchestration of cross-layer flow (DB + UI).

**الحالة**: acceptable لأنها lifecycle decision (boot-time).

### 3.17 main.py manages stale show-signal على startup

**الموقع**: `main.py:2906`.

**الكسر**: cross-process IPC cleanup.

**الأثر**: acceptable.

### 3.18 main.py manages backup of `_app` globals

**الموقع**: `main.py` `_app` container.

**الكسر**: ~25 attributes على module-level.

**الأثر**: testing complexity.

**الحالة في future**: مرشح. scoped state / DI.

### 3.19 main.py knows about client-mode-specific behaviors

**الموقع**: throughout main.py.

**الكسر**: 
- _is_client_mode() checks scattered.
- Skip DB، skip scheduler، start change_listener، start watchdog، install proxies.

**الأثر**: 3-mode logic coupling.

**الحالة**: acceptable.

### 3.20 main.py orchestrates change_listener's stop()

**الموقع**: `main.py:1541` (CF-1 cooperative stop).

**الكسر**: knows change_listener API.

**الأثر**: acceptable orchestration.

## 4. كسور هيكلية إضافية

### 4.1 main.py = "fat orchestrator"
3,014 سطر — largest file. 50+ markers. Mixes:
- Boot sequence (21 steps).
- Shutdown sequence (13 steps).
- check_queue main loop.
- Daily reset (5 attributes state machine).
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

### 4.2 Module-level `_app` globals
~25 attributes. testing requires careful setup/teardown.

### 4.3 21-step boot ordering brittleness
Removing/reordering = breaks dependencies.

### 4.4 Hidden cross-layer contracts
- F-12 main-thread atomic_reset_notified.
- R5-4 heartbeat (scheduler → rpc_app).
- R7-1 ContextVar (Communication middleware).
- Lock ordering invariant.
- Late-wizard restart env var.
- _shutting_down one-way latch.
- atexit registration order.

### 4.5 Marker density
~50+ markers في main.py.

### 4.6 Signal handling cross-platform
- SIGINT + SIGTERM + SIGBREAK conditionals.
- F-018 bridge timer.

### 4.7 Late-wizard restart workaround = brittle
- Process restart with env var loop guard.
- TRADEM_LATE_WIZARD_RESTART_ENV.
- KNOWN LIMITATION: relies على env preservation.

### 4.8 Daily reset state machine
- 5 `_app` attributes.
- Backoff schedule hardcoded.
- 2 trigger paths.

### 4.9 Hardcoded boot ordering = no DI
Adding new component = manual ordering في `_setup_*` functions.

### 4.10 Direct UI dialog instantiation
FirstRunDialog، SettingsWindow، DetailWindow imported directly.

### 4.11 Hardcoded role-based branches
`if _is_client_mode():` scattered throughout.

### 4.12 Hardcoded retry / backoff
- 3 retries per cycle، 15 per day daily reset.
- Backoff schedule [60، 120، 240، 600].
- 5s timeout على import idle wait.
- 5s timeout على backup worker wait.
- 10s timeout على import worker stop.
- 30s timeout على write_lock drain.

## 5. ملخّص الجدول

| الكسر | الاتجاه | الخطورة | تقرير | الحالة في future |
|-------|---------|---------|------|---------------------|
| main.py imports ALL layers | Lifecycle → All | acceptable orchestration | 02 | acceptable (DI optional) |
| main.py manages UI directly | Lifecycle ← UI | متوسطة-عالية | 02 | مرشح — UI orchestration split |
| _RootWindow في main.py | UI logic في entry | متوسطة | 02 | مرشح — minimize-to-tray policy |
| Late-wizard restart workaround | Lifecycle workaround for Communication monkey-patch | متوسطة | 03 | مرشح — depends on Communication redesign |
| main.py single-instance lock | Windows-specific | منخفضة | 05 | acceptable + cross-platform |
| launcher.py shared with Communication | shared ownership | متوسطة | 07 | مرشح — single owner |
| tray.py mixed UI/Lifecycle | shared ownership | منخفضة | 08 | acceptable |
| startup_manager primary Configuration & Identity | not Lifecycle-owned | منخفضة | — | acceptable |
| cutover_verify primary Communication | not Lifecycle-owned | منخفضة | — | acceptable |
| main.py manages QApplication | Qt framework coupling | متوسطة | 02 | acceptable for Qt app |
| main.py owns daily reset | F-12 main-thread + cross-layer | متوسطة | 06 | acceptable F-12 enforcement |
| main.py manages Sentry | cross-cutting | منخفضة | — | acceptable |
| main.py installs HTTP tracer (DIAG-HTTPS) | cross-cutting | منخفضة | — | acceptable diagnostic |
| main.py installs SHOW-SPY tracer | diagnostic | منخفضة | — | acceptable |
| main.py knows Backup worker | orchestration mixed مع backup | متوسطة | 02 | مرشح — backup may move to Services |
| main.py knows recovery flow | acceptable | منخفضة | 02 | acceptable boot-time |
| main.py manages stale show-signal | acceptable | منخفضة | 05 | acceptable |
| _app module-level globals (~25 attrs) | testing complexity | متوسطة | 02 | مرشح — scoped state / DI |
| _is_client_mode() scattered | hardcoded role logic | متوسطة | 02 | مرشح — strategy pattern |
| main.py orchestrates change_listener.stop() | acceptable | منخفضة | 02 | acceptable |
| 3,014-line main.py monolithic | structural | عالية | 02 | مرشح — split |
| 21-step boot ordering | brittleness | متوسطة | 02 | مرشح — declarative ordering |
| Hidden cross-layer contracts | F-12 + R5-4 + R7-1 + lock ordering | متوسطة-عالية | 11 | مرشح — explicit Protocol |
| Hardcoded retry/backoff (5+ values) | rigid | منخفضة | 02 | مرشح — config injection |
| Direct UI dialog imports | UI coupling | متوسطة | 02 | acceptable for desktop app |

## 6. ما يَعمل بشكل صحيح

### 6.1 main.py = single entry point
- Clear responsibility: orchestration.
- No business logic.

### 6.2 21-step boot sequence documented
- Every step has a marker.
- Dependencies explicit.

### 6.3 _shutting_down one-way latch (H-01)
- Idempotent shutdown.
- Tripwire-protected.

### 6.4 atexit safety net (MAIN-13)
- Lock released على every exit path.

### 6.5 Signal handling discipline
- Flag + main thread processing.
- F-018 bridge timer.

### 6.6 Fail-closed على critical errors
- Logging failure → native dialog + exit.
- Dir creation failure → native dialog + exit.
- Config corrupt → critical dialog + exit (MAIN-02).
- DB init failure → critical + return False.

### 6.7 Recovery flow integration
- DB empty + backup → offer restore.

### 6.8 R5-6 + SRV-08 + G-10 shutdown ordering
- Drain → workers stop → window cleanup → DB close.

### 6.9 F-12 main-thread atomic_reset_notified
- daily_reset enforces.

### 6.10 Tests pinned for critical invariants
- MAIN-13 atexit.
- F-018 SIGINT timer.
- H-01 idempotency.
- F-021 backup TOCTOU.
- F-022 backoff reset.

## 7. ملاحظات للمستقبل

### 7.1 الـ Closure (للـ future)
الـ lifecycle/future مَفتوح. الـ candidates للـ refactor (لا قرارات):
1. فَك main.py monolithic structure.
2. Declarative boot ordering (vs imperative).
3. DI / framework-managed lifecycle (vs `_app` globals).
4. UI orchestration split (split MainWindow/dialog management out of main.py).
5. launcher.py ownership decision (Lifecycle vs Communication).
6. Late-wizard restart workaround removal (depends on Communication redesign).
7. Cross-platform abstractions (single-instance، signals، service mode).
8. Backup orchestration may move to Services & Jobs.
9. Hidden cross-layer contracts → explicit Protocol.

> الشكل التنفيذي **مَفتوح للنقاش**. كاتب `future/` يُقَرِّر.

### 7.2 ما يَنتقل سلوكياً
documented في 16 (Preservation Summary).

### 7.3 ما لا يَنتقل بشكله الحالي
documented في 16 (Preservation Summary).
