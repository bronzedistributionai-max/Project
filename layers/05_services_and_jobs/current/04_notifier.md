# 04 — Notifier (`notifier.py`)

> **ملاحظة الملكية**: notifier يَستخدم QDialog (UI primitive). مَلكية مُشْتَرَكة بين Services & Jobs (notification dispatch service) و UI (modal display).

## 1. الغرض

`modules/notifier.py` (500 سطر) = modal QDialog يَعرض cases المُسْتَحَقَّة لـ deadline alert. يُسْتَدعى من scheduler check_cycle عبر `notification_queue`.

## 2. الفكرة الأساسية

### 2.1 لا يَرث BaseWindow عن قصد (lines 5-30)
**Tripwire** documented: BaseWindow inheritance يُؤَدِّي إلى pause notification queue + break multi-notification flow.

### 2.2 Singleton guard
- Only one notification window exists at a time.
- via `_active_window` + `_active_window_lock` + sentinel pattern (F-001، NTF-02، CLI-13).

### 2.3 Main-thread invariant
G-7: QDialog creation MUST be main thread.

### 2.4 Per-PC opt-out (R3-6)
`notifications_enabled_on_this_pc=False` mutes show().

## 3. السلوكيات الفعلية

### 3.1 Public surface
- `set_root(root_window)` — line 68.
- `set_view_details(fn)` — line 59.
- `show(candidates: list[dict])` — line 180.

### 3.2 Show flow

```python
def show(candidates):
    # G-7: main-thread invariant
    if QThread.currentThread() != _root.thread():
        raise RuntimeError(...)
    
    # R3-6: per-PC opt-out
    if not local_settings.notifications_enabled_on_this_pc():
        return
    
    # F-001 sentinel pattern: TOCTOU on _active_window
    with _active_window_lock:
        if _active_window is not None and _is_window_alive(_active_window):
            return  # already showing
        _active_window = _SENTINEL  # CLI-13: rollback on exception
    
    try:
        window = _build_dialog(candidates)
        # NTF-02: connect finished BEFORE assignment
        window.finished.connect(_on_finished)
        with _active_window_lock:
            _active_window = window
        window.show()
    except Exception:
        with _active_window_lock:
            if _active_window is _SENTINEL:
                _active_window = None  # CLI-13 rollback
        raise
```

### 3.3 F-001 sentinel pattern
- `_active_window = _SENTINEL` سُجِّل قبل البناء الفعلي.
- لو exception → CLI-13: rollback `_active_window = None`.
- لو success → assign real window.

### 3.4 NTF-02 finished.connect ordering
- `finished.connect(_on_finished)` BEFORE `_active_window = window`.
- لو signal handler wiring fails بعد assignment → notification window عالق.

### 3.5 F-007 destroyed-widget guard
في `_on_ok` / view-details click: try `_is_window_alive(window)` قبل state mutation.

### 3.6 F-033 setWindowFlags re-entrancy
Topmost relax بعد 5s. wrap setWindowFlags + show in RuntimeError guard — re-entrancy can delete widget mid-call.

### 3.7 F-006 per-row column resolution
Cross-workspace cases require dynamic column mapping per scope.
- `_scope_mappings` cache built per show() call.
- Fallback to hardcoded column names على exception (F-008).

### 3.8 LO-7 view_details guard
`_view_details_fn` MUST be wired قبل show — skip notification + log error لو missing.

### 3.9 Action logging
- "Dismiss" → history_db.log(NotificationActions.OK).
- "View Details" → history_db.log(NotificationActions.VIEWED_DETAILS) + callback.
- Logged BEFORE window closes.

## 4. القواعد والضمانات

### 4.1 Singleton (F-001)
**الضمان**: notifications لا تَتَكَدَّس.
**لو ضاع**: multiple windows → user confusion + queue stuck.

### 4.2 Main-thread (G-7)
**الضمان**: QDialog آمن.
**لو ضاع**: random Qt crashes.

### 4.3 NTF-02 finished BEFORE assign
**الضمان**: signal handler wired = recoverable على exception.
**لو ضاع**: window عالق إذا signal wiring fails بعد assignment.

### 4.4 CLI-13 sentinel rollback
**الضمان**: failed show() لا يَترك _active_window في حالة TOCTOU.

### 4.5 F-007 destroyed-widget guard
**الضمان**: late click على dialog مَحذوف لا يُحَطِّم.

### 4.6 F-033 setWindowFlags guard
**الضمان**: 5s topmost relax لا يَمْحَق widget.

### 4.7 F-006 per-row scope
**الضمان**: cross-workspace cases → correct column names.

### 4.8 R3-6 per-PC opt-out
**الضمان**: client PC يُمْكِن mute notifications مَحَلِّياً.

### 4.9 LO-7 view_details wired
**الضمان**: dead callback لا يَنْقُل user إلى لا شيء.

## 5. الـ Edge cases المُعالَجة

- C++-deleted QDialog during click → F-007 guard.
- TOCTOU on _active_window → F-001 sentinel + CLI-13 rollback.
- finished.connect() failure → NTF-02 ordering.
- setWindowFlags re-entrancy → F-033 RuntimeError guard.
- _view_details_fn missing → LO-7 skip + log.
- Cross-workspace columns → F-006 + F-008 fallback.
- winsound unavailable → graceful fall-through.
- design_tokens import fails → log + skip.
- Off-thread show() → G-7 RuntimeError.

## 6. التَعقيدات

- Qt-bound (PyQt6 dependency).
- Module-level globals: `_root`، `_view_details_fn`، `_active_window`، `_active_window_lock`.
- Sentinel pattern subtle.
- Tripwire documented (DO NOT change inheritance).

## 7. كسور الحدود

### 7.1 notifier → history_db
- log notification actions.
- acceptable cross-cutting (audit).

### 7.2 notifier → column_meta_db
- F-006 per-scope column resolution.
- domain knowledge (column roles).

### 7.3 notifier → utils.colors / deadline_status / setting_keys / local_settings / design_tokens
- cross-cutting consumption.
- acceptable.

### 7.4 notifier → PyQt6 directly
- modal QDialog.
- UI framework coupling.

## 8. الدليل المختصر

**File**: `modules/notifier.py` (500 سطر).
**Public**: set_root، set_view_details، show.
**Markers**: F-03، R3-6، G-7، LO-7، F-001، CLI-13، NTF-02، F-006، F-007، F-033، F-008.
**State**: `_root`، `_view_details_fn`، `_active_window`، `_active_window_lock`.
**Constants**: window 560×460 px، topmost relax 5000ms.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Singleton guard pattern.
- Main-thread invariant.
- Sentinel pattern + rollback.
- finished.connect ordering.
- destroyed-widget guard.
- per-row scope resolution.
- per-PC opt-out.
- Action logging قبل close.

### 9.2 ما لا يَنتقل بشكله الحالي
- Direct PyQt6 coupling.
- Module-level globals.
- BaseWindow tripwire-protected (don't inherit).

### 9.3 ما هو غير مَحسوم
- شَكل modal display (QDialog vs toast vs system notification).
- شَكل main-thread enforcement.
- شَكل ownership (Services dispatch vs UI display).
