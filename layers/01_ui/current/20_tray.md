# 20 — System Tray (modules/tray.py)

## 1. الغرض

`modules/tray.py` (524 سطر) — system tray icon + menu. 

> **ملاحظة موقع**: الملف يَقع تاريخياً في `modules/`، لكنه **سلوكياً ينتمي إلى UI** (system tray هو user-facing surface). يُغَطَّى في `01_ui/current/` لأنه UI من حيث المسؤولية.

## 2. الفكرة الأساسية

QSystemTrayIcon من PyQt6 — لا thread منفصل. Qt يَدير الـ tray في main event loop. 

API بسيط:
- `setup(root, callbacks)` — initialize icon + menu.
- `start()` — show.
- `stop()` — hide + cleanup.
- `set_error_icon()` / `set_normal_icon()` — thread-safe icon swap.
- `show_balloon(title, msg)` — toast/balloon notification.

## 3. السلوكيات الموجودة

### 3.1 Strongly-typed callbacks (HI-6)

```python
class TrayCallbacks(TypedDict, total=False):
    open: Callable[[], None]
    settings: Callable[[], None]
    backup: Callable[[], None]
    quit: Callable[[], None]
    welcome_wizard: Callable[[], None]  # optional (Patch 1 #19)

_REQUIRED_TRAY_CALLBACKS = frozenset({'open', 'settings', 'backup', 'quit'})
```

> **Pre-HI-6**: dict عادي. typo في key (`'create_backup'` بدل `'backup'`) → silent dead menu item.
> **Post-HI-6**: required keys check في `setup` → hard error في startup.

### 3.2 Module state (singleton)

```python
_tray: QSystemTrayIcon | None
_root  # main QMainWindow
_callbacks
_normal_icon, _error_icon
_events_subscribed: bool
```

singleton لأن واحد فقط tray icon per app.

### 3.3 Icon states

- **Normal**: `_normal_icon`، title = "Trademark Monitor".
- **Error**: `_error_icon` (red dot or similar)، title = "Trademark Monitor — Error!".
- swap عبر signals (thread-safe).

### 3.4 Menu items

- "Open" → callbacks['open'] → main_window show + raise.
- "Settings" → callbacks['settings'] → SettingsWindow.
- "Backup Now" → callbacks['backup'] → manual backup (background QThread).
- "Welcome Wizard" → callbacks['welcome_wizard'] (optional).
- separator.
- "Quit" → callbacks['quit'] → confirm + close.

### 3.5 Click on tray icon

- left click → activated → "open" callback.
- right click → menu.

### 3.6 Event_bus subscriptions

- `CIRCUIT_BREAKER_OPENED` → `set_error_icon`.
- `CIRCUIT_BREAKER_CLOSED` → `set_normal_icon`.
- (optionally) `DAILY_RESET_FAILED` → balloon notification.

### 3.7 Fallback icon (Snake.md 5.9)

لو asset files مَفقودة:
- `_create_fallback_icon(color)` — colored circle.
- `try/finally` على `painter.end()` لـ بعض Linux drivers.

### 3.8 Thread-safe icon swap

`QMetaObject.invokeMethod` بـ `Qt.ConnectionType.QueuedConnection` — أي thread يُمكنه أن يَستدعي `set_error_icon`، Qt يَمَرِّر إلى main thread.

## 4. القواعد والضمانات

### 4.1 HI-6 contract: required callbacks
typo → hard error في setup. لا silent dead items.

### 4.2 Idempotent stop
`stop()` آمن للنداء عدة مرات. لا exceptions على double stop.

### 4.3 Singleton state
لو `setup` نُودي مرتين بدون `stop`، الـ second يَحلّ محل الأول cleanly.

### 4.4 Event subscriptions = once
`_events_subscribed: bool` يَمنع double-subscribe.

### 4.5 Welcome wizard optional
الـ legacy callers (4 keys) keep working. الـ menu item يُتَجاوَز لو الـ key absent.

## 5. الحالات الخاصة والـ edge cases

### 5.1 لا tray support (Linux/headless)
- `QSystemTrayIcon.isSystemTrayAvailable()` returns False.
- main.py logs warning: "Tray unavailable — X button will quit".
- `_RootWindow.closeEvent` يَتعامل: لو لا tray → quit.

### 5.2 Icon resource بحجم خاطئ
- fallback icon (colored circle) generated.

### 5.3 QPainter exceptions على Linux drivers (Snake.md 5.9)
- `try/finally` على `painter.end()`.
- pixmap لا يَبقى locked.

### 5.4 set_error_icon من background thread
- QMetaObject.invokeMethod with Qt.ConnectionType.QueuedConnection.
- safe.

### 5.5 stop أثناء shutdown
- `_quit_app` يَستدعي `tray.stop()` قبل `_app.quit()`.
- لو emit signals عند close، `_quit_app` يُعالج.

## 6. المشاكل أو التعقيدات

### 6.1 موقع ملف غير متَّسق
في `modules/`، ليس في `ui/`. tray سلوكياً = UI. legacy decision.

### 6.2 module-level state
`_tray`, `_root`, `_callbacks` كل globals. testing صعب.

### 6.3 الـ callback dict pattern
HI-6 يَستخدم TypedDict، لكن invocation = `callbacks['open']()`. لا proper signal/slot.

## 7. الكسور الحدودية

- `from utils import event_bus` — acceptable (cross-cutting).
- `from utils.setting_keys import Events` — constants.
- يَستهلك Qt directly (`QSystemTrayIcon`, `QMenu`, `QPainter`).
- يَتلَقَّى callbacks من `main.py` (Lifecycle) — clean inversion.

> **observation**: tray يَنتمي لـ UI، **لكن** main.py يَستهلكه مباشرة (لا عبر UI proxy). هذا boundary "Lifecycle ← System UI" مَقبول لأن tray = entry point ثاني للـ user.

## 8. الدليل المختصر

- الملف: `modules/tray.py` (524 سطر) — موقع تاريخي.
- TypedDict: `TrayCallbacks`.
- Constants: `_REQUIRED_TRAY_CALLBACKS`، `_TITLE_NORMAL`، `_TITLE_ERROR`.
- Public functions: `setup`، `start`، `stop`، `set_error_icon`، `set_normal_icon`، `show_balloon`.
- Internal: `_create_fallback_icon`، event handlers.
- Markers: HI-6، Patch 1 (#19)، Snake.md 5.9.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Strongly-typed callback contract** — typo = startup error.
- **Thread-safe icon swap** عبر event-loop marshalling.
- **Idempotent stop**.
- **Fallback icon** على missing assets.
- **Optional callbacks** للـ feature flags (welcome_wizard).
- **Tray-unavailable graceful** (X يُغلق التطبيق).

### 9.2 ما لا يَجب نسخه
- موقع `modules/tray.py` — يَجب أن يَكون في `ui/tray.py` أو equivalent.
- module-level singletons — قد يَكون class مع DI.
- callback dict invocation — قد يَكون signals/events typed.

### 9.3 الـ open questions
- tray يَنقل إلى `ui/`؟
- tray menu items configurable user-side؟
- balloon notifications مَوْحَدة مع notifier؟
