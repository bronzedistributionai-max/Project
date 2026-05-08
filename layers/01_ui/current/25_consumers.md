# 25 — UI Consumers (من يَستهلك UI من خارجها)

## 1. الغرض

UI طبقة "interactive surface". لكنها أيضاً مُستَهلَكة من components خارجها — main.py، notifier، tray، event_bus callbacks. هذا التقرير يَجمَع.

## 2. الفكرة الأساسية

UI ليست مَعزولة. تُستَدعى من:
1. `main.py` (Lifecycle) لإنشائها وإيقافها.
2. `notifier` (Background service) لإنشاء detail windows.
3. `tray` callbacks لـ open/settings/backup/quit.
4. event_bus للـ refresh على data changes.

## 3. السلوكيات الموجودة

### 3.1 main.py → UI

```python
# في _setup_services
event_bus.set_root(_app.root)
notifier.set_root(_app.root)
notifier.set_view_details(lambda cases: _open_detail_window(cases))
_set_dialog_root(_app.root)

# في _setup_ui
_app.main_window = MainWindow(_app.root)

# في _setup_background
tray.setup(_app.root, {
    'open': _show_main_window،
    'settings': _open_settings،
    'backup': _create_backup،
    'quit': _quit_app،
    'welcome_wizard': _show_welcome_wizard،
})

# عند first run
if not app_config.exists():
    _wizard_saved = _show_first_run_wizard()
```

### 3.2 main.py → settings_window (بشكل غير مباشر)

`_open_settings` يُنشئ `SettingsWindow` ويَحتفظ بـ ref + destroyed.connect cleanup.

### 3.3 main.py → detail_window (عبر notifier callback)

```python
notifier.set_view_details(lambda cases: _open_detail_window(cases))
```

عند user click على notification:
1. notifier dispatch event.
2. main.py callback يُنشئ DetailWindow.
3. ref محفوظ في `_app._detail_window`.

### 3.4 notifier → DetailWindow

notifier (`modules/notifier.py`) لا يَستورد ui مباشرة. يُحَفِّز callback مَسجَّل في main.py — fully decoupled.

### 3.5 tray → main_window (عبر callbacks)

tray menu items → callbacks في main.py:
- 'open' → `_show_main_window` → `_app.root.show() + raise_() + activateWindow()`.
- 'settings' → `_open_settings` → `SettingsWindow(...)`.
- 'backup' → `_create_backup` → QThread worker.
- 'welcome_wizard' → `_show_welcome_wizard` → `FirstRunDialog(...).exec()`.
- 'quit' → `_quit_app` → confirmation + teardown.

### 3.6 event_bus → UI subscribers

موَثَّق في تقرير 21.

### 3.7 dialog_service consumed من غير UI

`dialog_service.show_error` و `show_success` يُسْتَدعيان من:
- main.py (startup errors).
- background workers في scheduler/notifier.
- import flow (success messages).
- backup completion.

## 4. القواعد والضمانات

### 4.1 set_root pattern موَحَّد
- `dialog_service.set_root(root)`.
- `event_bus.set_root(root)`.
- `notifier.set_root(root)`.
- `tray.setup(root, callbacks)`.

كل من يَنتمي لـ UI أو يَتفاعل معها يَأخذ root reference عبر setter.

### 4.2 Tray callbacks dependency inversion
tray لا يَعرف عن MainWindow أو SettingsWindow. main.py يُمَرِّر callbacks. clean inversion.

### 4.3 notifier/UI decoupled via callback
notifier لا يَستورد ui. main.py يَلعب dispatcher.

### 4.4 first_run_dialog can run بدون main.py orchestration
`FirstRunDialog().exec()` self-contained. لكن typically called من main.py.

## 5. الحالات الخاصة والـ edge cases

### 5.1 No tray availability
main.py logs warning، tray callbacks لا تُسَجَّل، X button يُغلق التطبيق بدلاً من hide.

### 5.2 main_window not created
لو startup يَفشل قبل `_setup_ui`، tray ما زال active لكن "open" callback لا يَجد main_window. fallback typically: لا يَفعَل شيء أو يُعَرض error.

### 5.3 dialog_service called قبل set_root
RuntimeError. main.py يَدعو set_root مبكراً.

### 5.4 _open_detail_window with empty cases
يَفتح empty window — DetailWindow's auto-close-on-empty يُغلقها فوراً.

### 5.5 first_run_dialog cancelled
main.py يُسَجِّل: "user cancelled OR wizard error — continuing as standalone".

## 6. المشاكل أو التعقيدات

### 6.1 main.py = orchestrator مَركَّب
يُتَرَجِم بين tray، notifier، event_bus، dialog_service، UI windows. ~3000 سطر، 12 مسؤولية.

### 6.2 ref cleanup ad-hoc
`_app._detail_window`، `_app._settings_window`، `_app._backup_worker` كلها تَحتاج destroyed.connect manual.

### 6.3 callbacks dict في tray.setup
TypedDict يُحسِّن، لكن invocation = `callbacks['open']()`. لا proper typed signal.

## 7. الكسور الحدودية

- main.py → UI: clean (Lifecycle creates UI).
- tray → UI: clean (via callbacks).
- notifier → UI: clean (via callback).
- event_bus → UI: clean (subscriber pattern).

> الـ consumers جميعاً clean. الـ kسور الحدودية الفعلية في الاتجاه المعاكس: UI → Repos (تقرير 22).

## 8. الدليل المختصر

- main.py: `_open_detail_window`، `_open_settings`، `_show_welcome_wizard`، `_create_backup`، `_show_main_window`، `_show_first_run_wizard`.
- tray: setup callbacks dict.
- notifier: `set_view_details(callback)`.
- event_bus: subscribe pattern.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Dependency inversion عبر callbacks** (tray، notifier).
- **set_root pattern** للـ singleton initialization.
- **decoupled lifecycle** (UI يُنشَأ من Lifecycle، ليس self-bootstrapping).

### 9.2 ما لا يَجب نسخه
- main.py orchestrator monolithic (12 مسؤولية).
- `_app._detail_window` ad-hoc ref management.
- callbacks dict (untyped invocation).

### 9.3 الـ open questions
- UI orchestration layer مستقلة (UI Coordinator)؟
- typed signal/slot أو event-driven UI bootstrapping؟
- declarative UI setup (declare windows + auto-instantiate on demand)؟
