# 08 — Tray Lifecycle (`tray.py`) — Touched-by

> **ملاحظة الملكية**: `modules/tray.py` (524 سطر) = **مَلكية أساسية: UI**. حُلِّل هنا فقط من زاوية lifecycle (setup على boot، stop على shutdown، event subscriptions).
>
> tray.py لا يَملك application lifecycle — `main.py` يَملكه. tray.py يَملك tray-icon-specific lifecycle.

## 1. الغرض

QSystemTrayIcon + menu (Open/Settings/Backup/[Welcome Wizard]/Quit) + icon state switching (normal ↔ error) + balloon notifications.

## 2. الفكرة الأساسية

### 2.1 UI primitive
- QSystemTrayIcon = Qt widget.
- Menu items = QAction.
- Icons = QIcon (loaded from assets أو procedurally generated).

### 2.2 Lifecycle integration
- `setup(root, callbacks)` called once في `_setup_background()`.
- `start()` shows icon.
- `stop()` cleanup + hide.
- Idempotent: setup() second call = warn + return.

### 2.3 Event-driven icon state
- `_on_breaker_opened_event` → set_error_icon (red).
- `_on_breaker_closed_event` → set_normal_icon (green).
- `_on_reset_failed_event` → balloon "Daily Reset Failed".
- `_on_db_health_degraded_safe` → balloon (throttled 1/300s).

### 2.4 Thread-safe via QueuedConnection
`set_error_icon`، `set_normal_icon`، `show_balloon` use `QMetaObject.invokeMethod(QueuedConnection)` لـ marshal من scheduler/worker thread.

### 2.5 Quit confirmation = main.py's job
tray.py invokes `callbacks['quit']()`. Confirmation (لو موجودة) في main.py's quit handler.

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
def setup(root, callbacks: TrayCallbacks)  # idempotent guard
def start()
def stop()
def set_error_icon()    # F-16 thread-safe
def set_normal_icon()   # F-16 thread-safe
def show_balloon(title, msg)  # Batch 01 thread-safe
```

### 3.2 TrayCallbacks contract (HI-6، lines 40-65)

```python
class TrayCallbacks(TypedDict):
    open: Callable[[], None]
    settings: Callable[[], None]
    backup: Callable[[], None]
    quit: Callable[[], None]
    welcome_wizard: NotRequired[Callable[[], None]]  # Patch 1 #19
```

**HI-6 validation** (lines 278-291): missing/non-callable keys raise `ValueError` immediately at setup time.

### 3.3 setup() flow (lines 248-349)

```python
def setup(root, callbacks):
    # Idempotency (lines 268-274)
    if _tray is not None:
        logger.warning('tray already set up')
        return
    
    # HI-6 callback validation
    _validate_callbacks(callbacks)
    
    # Load icons (Batch 09 QPainter try/finally)
    normal_icon, error_icon = _load_icons()
    
    # Create QSystemTrayIcon
    _tray = QSystemTrayIcon(normal_icon, parent=root)
    _tray.setToolTip('Trademark Monitor')
    
    # Build menu
    menu = QMenu(parent=root)
    menu.addAction('Open').triggered.connect(callbacks['open'])
    menu.addAction('Settings').triggered.connect(callbacks['settings'])
    menu.addAction('Backup').triggered.connect(callbacks['backup'])
    if 'welcome_wizard' in callbacks:  # Patch 1 #19
        menu.addAction('Welcome Wizard').triggered.connect(callbacks['welcome_wizard'])
    menu.addAction('Quit').triggered.connect(callbacks['quit'])
    
    _tray.setContextMenu(menu)
    _tray.activated.connect(_on_tray_activated)  # double-click
    
    # F-003: guard against double-subscribe
    if not _events_subscribed:
        event_bus.subscribe(Events.CIRCUIT_BREAKER_OPENED, _on_breaker_opened_event)
        event_bus.subscribe(Events.CIRCUIT_BREAKER_CLOSED, _on_breaker_closed_event)
        event_bus.subscribe(Events.DAILY_RESET_FAILED, _on_reset_failed_event)
        event_bus.subscribe(Events.DB_HEALTH_DEGRADED, _on_db_health_degraded_safe)  # F-07 R3
        _events_subscribed = True
```

### 3.4 start() (lines 359-371)

```python
def start():
    if _tray is None:
        logger.error('tray.start() before setup()')
        return
    _tray.show()
```

### 3.5 stop() — TRY-01 cleanup (lines 373-450)

```python
def stop():
    """Idempotent. Unsubscribes events، cleans up icon."""
    
    # Unsubscribe events
    if _events_subscribed:
        event_bus.unsubscribe(Events.CIRCUIT_BREAKER_OPENED, _on_breaker_opened_event)
        event_bus.unsubscribe(Events.CIRCUIT_BREAKER_CLOSED, _on_breaker_closed_event)
        event_bus.unsubscribe(Events.DAILY_RESET_FAILED, _on_reset_failed_event)
        event_bus.unsubscribe(Events.DB_HEALTH_DEGRADED, _on_db_health_degraded_safe)
        _events_subscribed = False
    
    if _tray is None:
        return
    
    # TRY-01 cleanup pre-hide (lines 407-443)
    # Prevent ghost tray icons on Windows when pending balloons re-engage Shell_NotifyIcon
    
    # 1. Block signals (no more events fired)
    _tray.blockSignals(True)
    
    # 2. Detach context menu (Batch 09)
    _tray.setContextMenu(None)
    
    # 3. Remove posted events (drop pending balloons)
    QApplication.removePostedEvents(_tray)
    
    # 4. Process pending events
    QApplication.processEvents()
    
    # 5. Unblock signals
    _tray.blockSignals(False)
    
    # 6. Hide icon
    _tray.hide()
    
    # 7. Reset state
    _tray = None
```

### 3.6 set_error_icon / set_normal_icon (F-16، lines 482-509)

```python
def set_error_icon():
    """Thread-safe: marshal to GUI thread."""
    if _tray is None:
        return
    QMetaObject.invokeMethod(
        _tray, '_set_icon_internal_error',
        Qt.ConnectionType.QueuedConnection
    )
```

### 3.7 show_balloon (Batch 01، lines 453-476)

```python
def show_balloon(title, msg):
    """Thread-safe: marshal to GUI thread via QueuedConnection.
    Called من scheduler worker thread.
    """
    if _tray is None:
        return  # tray destroyed
    
    QMetaObject.invokeMethod(
        _tray, 'showMessage',
        Qt.ConnectionType.QueuedConnection,
        Q_ARG(str, title),
        Q_ARG(str, msg),
        Q_ARG(QSystemTrayIcon.MessageIcon, QSystemTrayIcon.MessageIcon.Warning),
        Q_ARG(int, 5000)  # 5 seconds
    )
```

### 3.8 _on_db_health_degraded_safe (F-07 R3، lines 167-241)

```python
_db_health_last_balloon_at: float | None = None
_DB_HEALTH_BALLOON_THROTTLE_SECONDS = 300  # F-07 R3: 1 per 5 min

def _on_db_health_degraded_safe(payload):
    """Wrapped in try/except لـ never break event_bus dispatcher."""
    try:
        _on_db_health_degraded(payload)
    except Exception:
        logger.exception('tray DB_HEALTH_DEGRADED handler failed')

def _on_db_health_degraded(payload):
    global _db_health_last_balloon_at
    now = time.monotonic()
    if _db_health_last_balloon_at and (now - _db_health_last_balloon_at) < _DB_HEALTH_BALLOON_THROTTLE_SECONDS:
        return  # throttled
    _db_health_last_balloon_at = now
    
    # Inspect payload reason
    reason = payload.get('reason', 'unknown')
    if reason == 'cleanup_old_records_skip_streak':
        msg = 'History cleanup skipped repeatedly'
    elif reason == 'wal_checkpoint_incomplete':
        msg = 'WAL checkpoint backed up'
    else:
        msg = f'Database health degraded ({reason})'
    
    show_balloon('DB Health Warning', msg)
```

### 3.9 Batch 09 QPainter try/finally (lines 88-94)

```python
def _create_fallback_icon(color):
    """Procedurally generate colored circle icon."""
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(0, 0, 16, 16)
    finally:
        painter.end()  # Batch 09: prevent painter lock deadlock
    return QIcon(pixmap)
```

## 4. القواعد والضمانات

### 4.1 HI-6 callback validation
**الضمان**: typos في callback keys caught at setup.
**لو ضاع**: silently dead menu items.

### 4.2 F-16 thread-safe icon/tooltip
**الضمان**: cross-thread updates marshalled.
**لو ضاع**: Qt undefined behavior.

### 4.3 Batch 01 thread-safe show_balloon
**الضمان**: scheduler worker thread → main thread for showMessage.

### 4.4 F-003 guard against double-subscribe
**الضمان**: re-setup لا يُنتج 2x event handlers.

### 4.5 TRY-01 cleanup pre-hide
**الضمان**: لا ghost tray icons على Windows shutdown.

### 4.6 Batch 09 QPainter try/finally
**الضمان**: لا painter lock deadlock على exotic Linux drivers.

### 4.7 F-07 R3 DB_HEALTH balloon throttle
**الضمان**: 1 per 300s — لا spam.

### 4.8 _on_db_health_degraded_safe try/except
**الضمان**: handler exception لا يَكسر event_bus.

### 4.9 Idempotent setup
**الضمان**: second call warn + return.

### 4.10 Idempotent stop
**الضمان**: safe repeated calls.

### 4.11 Patch 1 #19 optional welcome_wizard
**الضمان**: dynamic menu items.

### 4.12 Quit callback delegation
**الضمان**: tray لا يُقَرِّر shutdown — main.py callback يُقَرِّر.

## 5. الـ Edge cases المُعالَجة

- setup() called twice → log warning + return.
- start() before setup() → error log + return.
- stop() before start() → idempotent.
- show_balloon() with `_tray is None` → early return.
- Icon load failure → fallback procedurally generated colored circles.
- Tray destroyed mid-balloon → TRY-01 drops via blockSignals + removePostedEvents.
- Concurrent show_balloon() + stop() → TRY-01 prevents ghost.
- DB_HEALTH_DEGRADED rapid succession → throttle.
- DB_HEALTH balloon handler exception → caught + logged + event_bus continues.
- QPainter lock issue على Linux → try/finally.
- Tray not available (headless Linux، Wayland without indicator) → fail silently (لا fallback to title bar icon).
- Process restart مع stale `_db_health_last_balloon_at` → throttle resets to None.

## 6. التَعقيدات

- 524 سطر — moderate.
- Module-level globals (`_tray`، `_root`، `_callbacks`، `_normal_icon`، `_error_icon`، `_events_subscribed`، `_db_health_last_balloon_at`).
- Thread-safety via QMetaObject.invokeMethod (QueuedConnection).
- TRY-01 cleanup steps (7 ordered ops).
- F-07 R3 throttle state.
- Batch 09 QPainter discipline.
- HI-6 TypedDict validation.

## 7. كسور الحدود (Lifecycle perspective)

### 7.1 tray.py owns tray-icon lifecycle
- setup, start, stop, icon state, balloons.
- NOT application lifecycle.

### 7.2 tray.py ← event_bus
- subscribes 4 events.

### 7.3 tray.py ← main.py callbacks
- TrayCallbacks dict.
- delegation pattern.

### 7.4 tray.py → PyQt6
- direct UI framework coupling.

### 7.5 tray.py ← scheduler (cross-thread)
- show_balloon called من scheduler worker.
- thread-safe via QueuedConnection.

### 7.6 _RootWindow.closeEvent (Batch 09) hides instead of closes
- main.py lifecycle policy.
- tray.py provides menu trigger.

## 8. الدليل المختصر

**File**: `modules/tray.py` (524 سطر).

**Public surface**: setup, start, stop, set_error_icon, set_normal_icon, show_balloon.

**State (module globals)**:
- `_tray` (QSystemTrayIcon).
- `_root`، `_callbacks`.
- `_normal_icon`، `_error_icon`.
- `_events_subscribed` (F-003).
- `_db_health_last_balloon_at` (F-07 R3).

**Markers**: HI-6، Patch 1 #19، Batch 09، TRY-01، F-003، F-07 R3، F-16، Batch 01.

**Constants**: `_DB_HEALTH_BALLOON_THROTTLE_SECONDS = 300`.

**Events subscribed**:
- `CIRCUIT_BREAKER_OPENED`.
- `CIRCUIT_BREAKER_CLOSED`.
- `DAILY_RESET_FAILED`.
- `DB_HEALTH_DEGRADED`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً (Lifecycle perspective)
- Setup/start/stop pattern.
- Idempotent guards.
- HI-6 callback contract validation.
- F-003 double-subscribe guard.
- F-07 R3 balloon throttling.
- TRY-01 cleanup pre-hide.
- Batch 09 QPainter try/finally.
- Quit callback delegation (tray ≠ shutdown decision).

### 9.2 ما لا يَنتقل بشكله الحالي
- Module-level globals.
- PyQt6 direct coupling.
- TypedDict callback contract (Python-specific).
- Hardcoded throttle (300s).

### 9.3 ما هو غير مَحسوم
- شَكل الـ tray (QSystemTrayIcon vs platform-native indicator vs cross-platform abstraction).
- شَكل الـ menu (declarative vs builder).
- شَكل الـ throttle (in-process timestamp vs distributed rate-limit).
- هل system tray يُسْتَبْدَل بـ persistent toast notifications؟

### 9.4 Ownership Note
tray.py **مَلكية أساسية UI**. lifecycle role = secondary (own tray-icon's setup/stop).

في `future/`:
- application lifecycle = main.py / Lifecycle layer.
- tray UI primitive = UI layer.
- coordination = callbacks pattern (current) أو event-driven.
