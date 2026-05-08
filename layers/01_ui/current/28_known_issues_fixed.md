# 28 — Known Issues — Fixed (UI Layer Historical)

## 1. الغرض

bugs تاريخية تم إصلاحها في UI، موثقة بـ markers. القارئ يَفهم: لماذا توجد بعض التَعقيدات.

## 2. الـ Marker Taxonomy في UI

| Prefix | المعنى |
|--------|--------|
| `M-N` / `M-NN` | Module/Maintenance fix |
| `ME-N` | Memory/lifetime fix (Qt-specific) |
| `F-NNN` | General fix |
| `Batch NN / Snake.md X.Y` | batched cleanup references |
| `Patch 1 #N` | Patch series |
| `UI-NN` | UI-specific fix |
| `HI-N` | Hot improvements |
| `R-N` | Review marker |
| `error.md #N` | Error fix series |

## 3. أهم الـ Fixes الموَثَّقة

### 3.1 ME-1 — destroyed.connect lifetime bugs
Pre: child window يَفعل `destroyed.connect(self._cleanup)` → لو parent يَموت first، lambda تَلتقط dead self → crash.
Post: WA_DeleteOnClose (ME-2) + careful closures.

### 3.2 ME-2 — WA_DeleteOnClose
Pre: QDialog default = hide() على close. C++ object alive حتى Python GC.
Post: `setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)` — deterministic deletion.

### 3.3 M-10 — sip.isdeleted root guard
Pre: `dialog_service.show_error` على dead root → process crash.
Post: `_root_alive()` check + try/except RuntimeError.

### 3.4 M-14 — show.signal throttle removed
في main.py (lifecycle، ليس UI تماماً). تَفاصيل في Lifecycle layer.

### 3.5 C-4 — BaseWindow cleanup try/finally
Pre: exception في unsubscribe → `event.accept()` لا يُنفَّذ → window غير قابل للـ delete.
Post: try/finally يَضمن accept يَحدث + resume.

### 3.6 F-12 — common_actions delete reentrancy lock (real Lock)
Pre: `getattr(fn, "_is_running")` flag = TOCTOU race.
Post: `_delete_lock = threading.Lock()`.

### 3.7 F-22 — try/finally على lock في common_actions
Pre: exception بعد lock acquire يَترك lock مَحجوز → silent permanent disable.
Post: try/finally guarantee release.

### 3.8 F-36 — lock guards critical section فقط (لا modal)
Pre: lock holds across confirmation modal → "phantom dead button" UX.
Post: modal بدون lock، lock فقط حول write + audit + publish.

### 3.9 F-36 patch — timeout=0.5s instead of blocking=False
Pre: instant False على contention → user retries manually.
Post: 0.5s blocking absorbs typical write window.

### 3.10 F-008 — common_actions resolves trademark column from case's scope
Pre: confirmation message يَستخدم active scope's trademark column → wrong name لـ cross-scope deletes.
Post: `column_meta_db.get_column_for_role_safe('trademark_name', scope=case.get('scope'))`.

### 3.11 F-016 — dialog_service guard ضد race
Pre: check + call separated by Qt thread → C++ delete في الـ middle → RuntimeError.
Post: try/except RuntimeError absorb.

### 3.12 F-007 — legacy ui/main_window.py removed
Pre: legacy file + redesign file = duplication.
Post: legacy deleted. **DO NOT recreate**.

### 3.13 F-033 parallel — UndoToast WA_DeleteOnClose
Pre: toast survives parent close → QTimer fires on dead C++.
Post: WA_DeleteOnClose + parent destroyed handler.

### 3.14 F-038 — dataclass imports from rpc_types
Pre: `from import_validator import WarningItem` في client mode → proxy callable، not dataclass → `isinstance` fails.
Post: `from utils.rpc_types import WarningItem`.

### 3.15 F-039 — date column detection (suspicious vs confident)
Pre: SQLite Excel-serial conversion classifies small ints as 1900-01-XX → import fails silently.
Post: `DetectedDateColumn` + `_DateConfirmDialog` + median_year heuristic.

### 3.16 F-017 — settings cache + generation in record_form
Pre: form opens، column_meta changes mid-edit، save uses old mapping → row في wrong columns.
Post: F-017 atomic snapshot guard.

### 3.17 UI-15 — settings_window worker drain على close
Pre: registry/backup workers continue post-close → fire slots into dead window or partial registry edit.
Post: closeEvent waits for workers.

### 3.18 Patch 1 #20 — Soft delete + Undo toast
new feature: soft delete + 30-day window + UndoToast widget.

### 3.19 Patch 1 #19 — Re-openable wizard
FirstRunDialog re-openable من tray menu "Welcome Wizard".

### 3.20 HI-2 — Synchronous post-write hooks في settings_db
لـ avoid stale cache in scheduler reads. UI subscribers benefit indirectly.

### 3.21 HI-6 — Strongly-typed tray callbacks
TypedDict + required keys check. typo = startup error.

### 3.22 Snake.md 5.3 — UndoToast deleteLater BEFORE hide
Pre: hide() raises لو parent destroyed → wrapper not reaped.
Post: deleteLater schedules first.

### 3.23 Snake.md 5.5 — destructive confirmations default=No
Pre: Enter/Space على unfocused dialog → delete!
Post: explicit Yes | No، default=No.

### 3.24 Snake.md 5.7 — wait_for_owned_workers no terminate
no `terminate()` ever — leaked daemon thread acceptable.

### 3.25 Snake.md 5.9 — QPainter try/finally
Pre: exception في paintEvent → painter.end() not called → pixmap locked.
Post: try/finally.

### 3.26 Snake.md 5.14 — UndoToast min/max width
Pre: setFixedWidth → clipped على narrow windows.
Post: min(320)/max(560) pair + reposition on resize.

### 3.27 Snake.md 5.16 — dialog_service GUI thread fast path
Pre: unconditional `QTimer.singleShot(0, ...)` → race بين 2 calls على same thread → second dialog behind first.
Post: direct call على GUI thread.

### 3.28 Snake.md 5.19 — BaseWindow cleanup failure → DB_HEALTH_DEGRADED
Pre: cleanup raises → leaked pause counter → silent notification freeze.
Post: publish DB_HEALTH_DEGRADED على cleanup exception.

### 3.29 Batch 07 / Snake.md 6.13 — pause_notifications failure self-disabling
Pre: pause raises → `_should_pause=True` → resume on close → counter underflow.
Post: pause failure → `_should_pause=False` → no resume.

### 3.30 Batch 09 / Snake.md 5.5 — explicit Yes | No
نفس Snake.md 5.5 (above).

### 3.31 BUG-02 — common_actions delete audit failure → rollback
Pre: audit failure logged warning، delete commit anyway → legal-compliance gap.
Post: re-raise → rollback whole.

### 3.32 BUG-03 — undelete audit failure → rollback
نفس BUG-02 لـ undelete.

### 3.33 PU-2 — DELETE first، log second
ordering invariant.

### 3.34 PU-9 — drop case_id من _warned_invalid_deadline على delete
prevents stale dedup مَنع warnings لـ recycled rowids.

### 3.35 PU-12 — bulk delete: لا "X of Y" partial
delete_cases_batch atomic. message reflects 0 أو all.

### 3.36 error.md #27 — CASE_RESTORED ≠ CASE_ADDED
موَ ثَّق في تقرير 21.

### 3.37 R3-4 — first run wizard
new feature.

### 3.38 R4-8 — IP در audit
v19 schema. UI نظرياً يَعرض. (2.17 = gap محتمل).

### 3.39 F-26 — TLS required default
في server. wizard's probe_health updated لـ HTTPS-first (Wizard-bug fix 2026-04-20).

### 3.40 F-012 (UI-side) — UNC paths من validated host
في first_run_dialog. SMB injection prevention.

## 4. ملخّص

~40 marker موَثَّق في الـ UI layer. الأنماط الأهم:
- **Qt lifetime / memory** (ME-1, ME-2, M-10, F-016).
- **Thread-safe Qt access** (sip.isdeleted, QTimer.singleShot, QMetaObject).
- **Cleanup discipline** (C-4, F-22, BaseWindow contract).
- **Worker drain without terminate** (Snake.md 5.7, UI-15).
- **destructive confirmations safety** (Snake.md 5.5).
- **Audit failure rollback** (BUG-02, BUG-03).
- **Soft delete + Undo** (Patch 1 #20).
- **Cross-mode imports** (F-038).
- **Date detection user-confirmed** (F-039).
- **Cache snapshot atomicity** (F-017).

## 5. ملاحظات للمستقبل

كل bug تاريخي = invariant خفي يَجب أن يَنتقل سلوكياً. الـ implementations Qt-specific لا تَنتقل، لكن الـ guarantees تَنتقل:
- "lock guards critical section فقط، لا user-think-time".
- "pre-modal lock = phantom dead button".
- "cleanup try/finally = lifecycle safety".
- "GUI thread fast path = ordering determinism".
- "audit failure = rollback" (compliance).
- "destructive default=No" (UX safety).
- "WA_DeleteOnClose equivalent" (deterministic teardown).
- "Worker drain bounded، no force-kill" (lock safety).
