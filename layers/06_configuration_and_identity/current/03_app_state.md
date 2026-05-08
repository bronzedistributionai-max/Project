# 03 — App State (`app_state.py`)

## 1. الغرض

`utils/app_state.py` (364 سطر) = central state manager يَحُلّ 3 مَشاكل معمارية:
- **Circular imports** (يُسْتَورَد من الجميع، لا يَستورِد شيئاً من المشروع).
- **Multi-window coordination** (counter بدلاً من boolean).
- **Thread safety** (RLock + ContextVar).

يُدير: pause/resume notifications، active scope (identity)، per-request scope (R7-1)، import slot، import cancellation.

## 2. الفكرة الأساسية

### 2.1 Identity ≠ User
**ليس per-user authentication** — single-user desktop app:
- **Token** (في app_config) = sole authentication proof.
- **Scope** (في app_state) = primary routing dimension (workspace).
- **Active scope** persisted في settings_db.ACTIVE_SCOPE.
- **Per-request scope** في ContextVar (R7-1: RPC isolation).

### 2.2 Active vs Current scope distinction (R7-1 + R6-6 + F-012)

| ContextVar | الموقع | الاستخدام |
|------------|---------|-----------|
| `_active_scope` (singleton) | UI threads | يَكتب من Settings UI، يَقرأ من DB enrichment |
| `_current_scope_cv` (ContextVar) | RPC worker threads | يَكتب من X-Caller-Scope middleware، يَقرأ من cases_db._resolve_scope |

**get_active_scope()** يَفضل `_current_scope_cv` على `_active_scope` لـ RPC isolation.

### 2.3 Pause counter (Batch 07 / Snake.md 6.13)
boolean → counter لـ multi-window coordination:
- BaseWindow opens → pause_notifications().
- BaseWindow closes → resume_notifications().
- Counter > 0 → notifications paused.

### 2.4 Import slot (F-04 + G-10)
Single global slot prevents concurrent imports:
- `try_acquire_import_slot()` returns True/False.
- `release_import_slot()`.
- `import_slot()` context manager (F-04).
- `register_import_canceller(fn)` for cooperative cancellation (G-10).

## 3. السلوكيات الفعلية

### 3.1 Public surface

**Pause/resume**:
```python
pause_notifications()
resume_notifications()
is_notifications_paused() → bool
pause_count() → int  # diagnostic
```

**Scope (identity)**:
```python
get_active_scope() → str | None
set_active_scope(scope: str | None)
load_active_scope_from_settings()
set_current_scope(scope: str | None)  # R7-1 ContextVar
reset_current_scope()
```

**Import slot**:
```python
try_acquire_import_slot() → bool
release_import_slot()
is_import_active() → bool
import_slot() → context manager
register_import_canceller(fn)
signal_import_cancel()
wait_for_import_idle(timeout)  # F-18 Qt event loop pumping
```

### 3.2 ContextVar initialization

```python
# Line 40
_current_scope_cv: ContextVar[str | None] = ContextVar('current_scope', default=None)
```

### 3.3 RLock protection

```python
# Line 20
_lock = threading.RLock()  # F-17: re-entrant for callbacks
```

Re-entrant: callbacks (UI signals) may re-acquire while holding.

### 3.4 Pause counter (F-17 + Batch 07 / Snake.md 6.13)

```python
def pause_notifications():
    with _lock:
        global _pause_count
        _pause_count += 1

def resume_notifications():
    with _lock:
        global _pause_count
        if _pause_count > 0:
            _pause_count -= 1
        else:
            logger.warning('mismatched resume_notifications call')

def is_notifications_paused() → bool:
    with _lock:
        return _pause_count > 0
```

### 3.5 Active scope flow

```python
def set_active_scope(scope):
    with _lock:
        global _active_scope
        _active_scope = scope

def get_active_scope() → str | None:
    # R7-1 priority: per-request ContextVar first
    cv_scope = _current_scope_cv.get()
    if cv_scope is not None:
        return cv_scope
    # Fallback to singleton
    with _lock:
        return _active_scope

def load_active_scope_from_settings():
    # Called from main._setup_services
    scope = settings_db.get_string(SystemKeys.ACTIVE_SCOPE)
    set_active_scope(scope)
```

### 3.6 R7-1 per-request scope

```python
def set_current_scope(scope):
    # Called from rpc_app middleware
    _current_scope_cv.set(scope)

def reset_current_scope():
    _current_scope_cv.set(None)
```

### 3.7 F-012 freeze/unfreeze removed

Pre-fix (R6-6 attempt):
- `freeze_active_scope()` + `unfreeze_active_scope()` على server boot.
- Idea: prevent server PC's UI tabs from poisoning RPC scope.

Post-fix (F-012):
- Removed entirely.
- ContextVar isolation sufficient.
- Pre-fix caused visual freezing of server UI tabs (Issues 001/002/008).

### 3.8 Import slot (F-04)

```python
_import_active = False
_import_canceller: Callable | None = None

def try_acquire_import_slot() → bool:
    with _lock:
        if _import_active:
            return False
        _import_active = True
        return True

def release_import_slot():
    with _lock:
        global _import_active
        _import_active = False

@contextmanager
def import_slot():
    if not try_acquire_import_slot():
        raise ImportInProgress()
    try:
        yield
    finally:
        release_import_slot()
```

### 3.9 Import cancellation (G-10)

```python
def register_import_canceller(fn):
    with _lock:
        global _import_canceller
        _import_canceller = fn

def signal_import_cancel():
    with _lock:
        if _import_canceller:
            _import_canceller()  # cooperative — may set cancel_event
```

### 3.10 wait_for_import_idle (F-18)

```python
def wait_for_import_idle(timeout=10.0):
    """Wait for import slot to be released. Pumps Qt events to avoid GUI freeze."""
    deadline = time.monotonic() + timeout
    while is_import_active() and time.monotonic() < deadline:
        QApplication.processEvents()  # F-18: event loop pumping
        time.sleep(0.05)
```

Used على shutdown (main._quit_app) to allow in-flight import to complete or cancel.

## 4. القواعد والضمانات

### 4.1 F-17 RLock re-entrant
**الضمان**: callbacks (UI signals) safe to re-acquire.
**لو ضاع**: deadlock في nested signal chain.

### 4.2 R7-1 per-request scope ContextVar
**الضمان**: RPC worker threads isolated from server PC's UI scope.
**لو ضاع**: cross-workspace data leak.

### 4.3 F-012 ContextVar replaces freeze/unfreeze
**الضمان**: لا dead-code freeze على server.
**لو ضاع**: visual freezing + complexity.

### 4.4 Batch 07 / Snake.md 6.13 pause counter
**الضمان**: multiple windows coordinate without boolean overflow.
**لو ضاع**: 2nd window resumes prematurely.

### 4.5 Mismatched resume_notifications WARN
**الضمان**: bugs visible في logs.

### 4.6 F-04 import slot context manager
**الضمان**: لا 2 concurrent imports.

### 4.7 G-10 cancellation protocol
**الضمان**: shutdown can cancel in-flight import.

### 4.8 F-18 Qt event loop pumping
**الضمان**: GUI لا يَتَجَمَّد على wait_for_import_idle.

### 4.9 No imports from project modules
**الضمان**: safe to import from anywhere (no circular).
**لو ضاع**: import order bugs.

## 5. الـ Edge cases المُعالَجة

- Mismatched resume_notifications → WARN log + clamp.
- Concurrent set_active_scope → RLock serializes.
- ContextVar accessed before set → returns default None.
- get_active_scope في server thread → ContextVar (per-request).
- get_active_scope في UI thread → singleton fallback.
- import_slot على already-active import → returns False (try_acquire) أو raises (context manager).
- wait_for_import_idle timeout → returns False after deadline.
- signal_import_cancel without canceller registered → no-op.
- ContextVar reset في nested calls → previous value restored automatically (Python ContextVar semantics).
- Server boot with no persisted scope → load_active_scope_from_settings returns None.

## 6. التَعقيدات

- 364 سطر — moderate.
- Mixed concerns:
  - Pause counter.
  - Active scope (singleton).
  - Per-request scope (ContextVar).
  - Import slot.
  - Import cancellation.
- Dead-code cleanup history (R6-6 → F-012 freeze removal).
- ContextVar semantics subtle (per-task vs per-thread vs per-request).

## 7. كسور الحدود

### 7.1 app_state imports nothing from project
- Pure stdlib (threading، contextvars).
- Designed لـ "imported by all".
- **Role model**.

### 7.2 Consumers integrate ContextVar via middleware
- rpc_app sets _current_scope_cv from X-Caller-Scope header.
- cases_db._resolve_scope reads via get_active_scope().
- main._setup_services calls load_active_scope_from_settings().

### 7.3 Settings_db relation
- Indirect via load_active_scope_from_settings.
- ACTIVE_SCOPE persisted في DB-backed settings.

### 7.4 BaseWindow integration
- pause_notifications على __init__.
- resume_notifications على closeEvent.

### 7.5 Notifier integration
- is_notifications_paused() checked by scheduler tick before showing.

### 7.6 Import flow integration
- import_window.py uses try_acquire_import_slot.
- Server rpc_app uses globals لـ session ownership (separate concept).

## 8. الدليل المختصر

**File**: `utils/app_state.py` (364 سطر).

**Public surface**: pause_notifications, resume_notifications, is_notifications_paused, pause_count, get_active_scope, set_active_scope, load_active_scope_from_settings, set_current_scope, reset_current_scope, try_acquire_import_slot, release_import_slot, is_import_active, import_slot (context mgr), register_import_canceller, signal_import_cancel, wait_for_import_idle.

**State (module globals)**:
- `_lock` (RLock، F-17).
- `_pause_count` (int).
- `_active_scope` (str | None).
- `_current_scope_cv` (ContextVar).
- `_import_active` (bool).
- `_import_canceller` (Callable | None).

**Markers**: F-04، F-12 / F-012، F-17، F-18، G-10، Batch 07 / Snake.md 6.13، Issues 001 / 002 / 008، R6-6 (removed)، R7-1.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Active scope vs current scope distinction.
- ContextVar-based per-request isolation (R7-1).
- Pause counter pattern (multi-window).
- Mismatched resume WARN.
- Import slot context manager.
- Cancellation protocol (G-10).
- Qt event loop pumping على wait (F-18).
- No project imports (clean foundation).

### 9.2 ما لا يَنتقل بشكله الحالي
- Module-level globals.
- Mixed concerns (pause + scope + import slot).
- Direct Qt coupling في wait_for_import_idle (F-18).

### 9.3 ما هو غير مَحسوم
- شَكل الـ identity model (single token vs per-user vs OAuth).
- شَكل الـ scope propagation (ContextVar vs explicit param vs metadata).
- شَكل الـ pause coordination (counter vs flag vs message bus).
- شَكل الـ import slot (in-process vs distributed).
- هل cancellation يَكون cooperative vs preemptive؟
- هل multi-tenant scope يُدعَم؟
- هل per-user identity يُضاف؟
