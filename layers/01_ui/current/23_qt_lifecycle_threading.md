# 23 — Qt Lifecycle + Threading Patterns

## 1. الغرض

UI يَستخدم patterns متَكَرِّرة لـ Qt lifecycle (object destruction، widget cleanup) + threading (background workers، marshalling). تَوحيدها في تقرير واحد.

## 2. الفكرة الأساسية

PyQt6 = Python wrappers حول C++ Qt objects. تَناقض الـ two memory models يُنشئ فجوات tricky:
- Python GC أَسرع أو أَبطأ من C++ destructor.
- C++ object destroyed لكن Python wrapper alive → `RuntimeError` على access.
- Python wrapper destroyed لكن signals متَّصلة → "QObject destroyed while signal pending".

UI الحالية تَتعامل مع هذه عبر patterns موَحَّدة (تقريباً).

## 3. السلوكيات الموجودة

### 3.1 `WA_DeleteOnClose=True` (ME-2)

كل `BaseWindow` و `UndoToast` يَستخدم:
```python
self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
```

السبب: default behavior لـ `QDialog.close()` = `hide()` (الـ object alive). الـ flag يَجعَل close يُحَفِّز deletion فوراً.

### 3.2 `sip.isdeleted` checks (M-10)

```python
from PyQt6 import sip

def _root_alive():
    return _root is not None and not sip.isdeleted(_root)
```

يُسْتَخدَم في `dialog_service` و `settings_window` (`_is_window_alive`) للـ guard ضد C++ destruction.

### 3.3 `try/except RuntimeError` على Qt accesses

```python
try:
    if _root_alive():
        QMessageBox.critical(_root, ...)
except RuntimeError:
    pass  # C++ deleted between check and call
```

الـ race بين check و call:
- check: `sip.isdeleted` → False.
- (Qt thread destroys object).
- call: RuntimeError.

absorbing الـ RuntimeError = soft failure.

### 3.4 `QTimer.singleShot(0, callback)` for marshalling

```python
QTimer.singleShot(0, lambda: QMessageBox.critical(...))
```

من background thread → callback يُنفَّذ على main thread (next event loop iteration).

استخدام:
- `dialog_service.show_error/show_success`.
- `event_bus` callbacks.
- `tray.set_error_icon`.

### 3.5 `QMetaObject.invokeMethod` (alternative marshalling)

```python
QMetaObject.invokeMethod(target, 'method_name',
                        Qt.ConnectionType.QueuedConnection,
                        Q_ARG(...))
```

أقوى من `QTimer.singleShot` (typed argument passing). يُسْتَخدَم في `tray.py` للـ icon swap.

### 3.6 QThread workers + `wait_for_owned_workers` (BaseWindow mixin)

UI يَستخدم QThread لـ:
- backup creation (settings_window).
- registry edits (settings_window startup).
- excel import processing (import_window — typically delegated إلى excel_importer).

`wait_for_owned_workers`:
1. `quit()` parallel.
2. `wait(timeout_ms)` per worker.
3. `disconnect()` finished/error signals.
4. **No `terminate()`** — يُمكن أن يَترك write_lock locked.

### 3.7 `destroyed.connect` للـ ref cleanup

في `main.py`:
```python
win = DetailWindow(cases)
_app._detail_window = win  # prevent GC
win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
win.destroyed.connect(lambda: setattr(_app, '_detail_window', None))
```

السبب:
- main.py يَحتفظ بـ ref ليَمنع GC.
- بدون cleanup، الـ ref يَبقى → window غير قابل للـ destruction.
- `destroyed.connect` يَزيل الـ ref بعد C++ destruction → Python wrapper يُحَرَّر.

### 3.8 `setParent(None)` في some paths

عند detach widget من parent قبل destroy:
- يَمنع parent من محاولة destroy child بعد child مَدَمَّر.
- خاصة في dynamic UI rebuilds.

### 3.9 paintEvent custom

`_BackgroundWidget` في main_window:
- override `paintEvent`.
- `QPainter` + gradients + blobs.
- `try/finally` على `painter.end()` (Snake.md 5.9 pattern).

### 3.10 Event filters

`UndoToast` يَستخدم `installEventFilter(parent)` لـ track parent resize:
```python
def eventFilter(self, watched, event):
    if event.type() == QEvent.Type.Resize and watched is self.parentWidget():
        self._reposition()
    return super().eventFilter(watched, event)
```

### 3.11 Lazy module imports داخل UI methods

```python
def _on_open_window(self):
    from ui.redesign.detail_window import DetailWindow  # lazy
    win = DetailWindow(...)
```

السبب:
- avoid circular imports.
- avoid loading every UI module at startup.
- compatible مع client mode proxy install timing.

## 4. القواعد والضمانات

### 4.1 ME-2: WA_DeleteOnClose دائماً
كل QDialog يَجب أن يَكون `WA_DeleteOnClose=True`. بدونها، widget alive في memory حتى Python GC.

### 4.2 sip.isdeleted قبل any Qt access في cross-thread context
`dialog_service`، `settings_window`، أي place يَستلم event من thread.

### 4.3 QTimer.singleShot(0, ...) للـ thread-marshalling
كل Qt access من non-main thread.

### 4.4 No terminate() على QThread
write_lock + import-slot قد يَكون held. terminate = leaked locks دائمة.

### 4.5 destroyed.connect للـ refs في AppState
main.py: detail_window، settings_window، backup_worker كلها لها ref + destroyed.connect cleanup.

### 4.6 paintEvent try/finally على QPainter
`painter.end()` مَضمون ليَمنع pixmap locks (Snake.md 5.9).

### 4.7 Lazy imports = client-mode safety
top-level imports في UI تَلتقط real modules لو قبل proxy install.

## 5. الحالات الخاصة والـ edge cases

### 5.1 Window closed أثناء worker running
`wait_for_owned_workers` يَنتظر timeout_ms. لو worker لا يَنتهي، daemon thread leaked.

### 5.2 Signal emit بعد window destroyed
`finished.disconnect()` يَمنع slot dispatch. لكن لو signal emit حدث بالفعل قبل disconnect، slot يُنفَّذ.

### 5.3 Modal dialog stack
`QMessageBox.critical(...)` modal — يَحجب باقي main thread. لو 2 calls متَتالية بدون singleShot، second modal قد يَظهر خلف first على بعض WMs.

### 5.4 Event loop reentrancy
modal dialog يُشَغِّل nested event loop. lo background thread يَنشر event، callback يَعمل أثناء الـ modal مفتوحة. قد يَنتج crashes نادرة.

### 5.5 Frozen build PyInstaller
`sys._MEIPASS` يَحوي assets. `theme.py` و `tray.py` يَتعاملان. lazy imports يَجب أن لا تَفشل في frozen.

## 6. المشاكل أو التعقيدات

### 6.1 patterns inconsistent بين files
بعض files تَستخدم `_is_window_alive` (settings_window). أخرى تَستخدم `_root_alive` (dialog_service). نفس الفكرة، implementations مختلفة.

### 6.2 lazy imports inconsistent
UI files mixed: top-level + lazy. لا convention صريحة.

### 6.3 RuntimeError absorbed broadly
`try: ... except RuntimeError: pass` في كل مكان. yes يَحمي من crashes، لكن يُخفي bugs.

### 6.4 destroyed.connect closures
lambdas تَلتقط `self`. لو closure يَحمل ref → window لا يُدَمَّر. الـ pattern:
```python
win.destroyed.connect(lambda: setattr(_app, '_x', None))
```
آمن لأنه يَلتقط `_app` (long-lived) وليس الـ window نفسها.

## 7. الكسور الحدودية

- لا. هذه patterns داخلية للـ UI (Qt-specific).

## 8. الدليل المختصر

- WA_DeleteOnClose: BaseWindow، UndoToast.
- sip.isdeleted: dialog_service، settings_window.
- QTimer.singleShot(0, ...): dialog_service، event_bus marshalling.
- QMetaObject.invokeMethod: tray.
- wait_for_owned_workers: BaseWindow mixin.
- destroyed.connect: main.py refs.
- Markers: ME-1، ME-2، M-10، Snake.md 5.9، Snake.md 5.16، F-016.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Deterministic teardown** عبر WA_DeleteOnClose أو equivalent.
- **Liveness checks** قبل cross-thread Qt access.
- **Marshalling إلى main thread** كل UI mutation.
- **No-terminate policy** على worker threads (لـ lock safety).
- **Ref cleanup عبر destroy signal**.
- **try/finally على resource handles** (QPainter، file handles).
- **Lazy imports** للـ proxy/timing-sensitive code paths.

### 9.2 ما لا يَجب نسخه
- `sip.isdeleted` (Qt-specific).
- `WA_DeleteOnClose` (Qt-specific).
- `destroyed.connect` (Qt-specific).
- `try: ... except RuntimeError: pass` overuse.
- Inconsistent lazy vs top-level imports.

### 9.3 الـ open questions
- framework أحدث (Qt 7? Web UI?) كيف يَتعامل مع lifetime؟
- typed signals/slots (Qt's existing وَلكن غير مُستَفاد)؟
- structured concurrency (لا QThread, بل asyncio)؟
- automatic ref cleanup عبر weakref؟
