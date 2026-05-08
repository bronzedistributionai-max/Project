# 03 — Dialog Service

## 1. الغرض

`ui/dialog_service.py` (165 سطر) — كل user-facing modal dialogs (errors + successes). أصغر ملف لكنه نقطة حرجة جداً للـ thread safety والـ Qt lifetime.

## 2. الفكرة الأساسية

`utils/helpers.py` يَجب أن يَكون framework-independent. Qt dialog code لا يَنتمي إليه. هذا الملف هو الموقع الوحيد الصحيح للـ dialogs.

النَموذج: **module-level singleton root + lazy thread-safe dispatchers**.

## 3. السلوكيات الموجودة

### 3.1 set_root pattern

```python
# main.py عند startup
dialog_service.set_root(_app.root)
```

- يُسَجَّل مرة واحدة.
- كل dialog لاحقاً يَستخدم `_root` كـ parent.
- نفس الـ pattern مثل `event_bus.set_root` و `notifier.set_root`.

### 3.2 الـ Public API

- `show_error(title, message)`: critical dialog.
- `show_success(title, message)`: information dialog.

### 3.3 Thread-safe dispatch (Batch 09 / Snake.md 5.16)

```python
if _on_gui_thread():
    QMessageBox.critical(_root, title, message)  # synchronous
else:
    QTimer.singleShot(0, lambda: QMessageBox.critical(...))  # marshalled
```

**Two paths**:
- على GUI thread → call مباشر → **deterministic ordering** (مهم لو dialogs متَتالية).
- على thread خارجي → `QTimer.singleShot(0, ...)` → marshalled إلى main thread.

### 3.4 sip.isdeleted guard (M-10)

```python
def _root_alive() -> bool:
    if _root is None:
        return False
    return not sip.isdeleted(_root)
```

أثناء shutdown، الـ QMainWindow قد يَكون C++-deleted بينما background threads ما زالت تَستدعي `show_error`. بدون الـ guard:
- `QMessageBox.critical(_root, ...)` يَدَرَك dangling pointer → process crash.
- `sip.isdeleted` هو الطريق Pythonic للكَشف.

## 4. القواعد والضمانات

### 4.1 لا يُمكن `show_error` بدون `set_root`
`set_root(None)` يَرفع `RuntimeError`. مَنع early.

### 4.2 Logging دائماً قبل dialog
حتى لو الـ root مَيت، الـ error يُسَجَّل في log → diagnostics لا تَضيع.

### 4.3 RuntimeError absorbed
لو الـ C++ object يُحذَف بين `_root_alive` check والـ `QMessageBox.critical`:
- `RuntimeError` يُلتَقط ويُتَجاهَل.
- لا process crash.

### 4.4 Snake.md 5.16: deterministic ordering on GUI thread
سابقاً unconditional `QTimer.singleShot(0, ...)` — dialogs متَتالية كانت تَتسابق. dialog ثاني قد يَظهر **خلف** الأول على بعض window managers.
بعد الـ fix: مباشر على GUI thread = deterministic.

### 4.5 F-016 — guard ضد race في الـ deferred path
```python
def _show():
    try:
        if _root_alive():
            QMessageBox.critical(_root, title, message)
    except RuntimeError:
        pass
```
- check قبل call.
- catch RuntimeError بعد call (race بين check و call).

## 5. الحالات الخاصة والـ edge cases

### 5.1 sip exception
لو `sip.isdeleted` نفسها تَرفع (corrupt state)، `_root_alive` يَعتبر "dead" — fail-closed.

### 5.2 QApplication.instance() is None
في `_on_gui_thread`: لو لا QApplication، يَعتبر "not on GUI thread" → defer إلى `QTimer.singleShot`. قد يَفشل (لا event loop) — لكن safer من الـ direct call.

### 5.3 schedule failure
لو `QTimer.singleShot` نفسه يَفشل (rare): error log، لكن عملية التطبيق تَستمر.

## 6. المشاكل أو التعقيدات

### 6.1 Module-level singleton
`_root` global. `set_root` يَجب أن يُسْتَدعى مرة واحدة فقط. لو تُسْتَدعى مرة ثانية بـ root آخر، سلوك غير محدد.

### 6.2 لا queue للـ dialogs
لو 10 errors في وقت واحد، 10 dialogs تَفتح. لا rate-limit، لا dedup.

### 6.3 Synchronous path يَحجز event loop
على GUI thread، `QMessageBox.critical` modal — يَحجز كل ما هو غير-modal. فترة طويلة من dialog → app يَبدو مَجَمَّداً.

## 7. الكسور الحدودية

- يَستورد `from PyQt6 import sip` — اعتماد direct على Qt internals.
- يَستورد `from PyQt6.QtCore import QTimer` و `from PyQt6.QtWidgets import QMessageBox`.
- لا يَعرف عن repos أو services — clean.

## 8. الدليل المختصر

- الملف: `ui/dialog_service.py` (165 سطر).
- Functions: `set_root`، `show_error`، `show_success`.
- Helpers: `_root_alive`، `_on_gui_thread`.
- Markers: M-10، F-016، Batch 09 / Snake.md 5.16.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Thread-safe dispatch**: كل dialog mutation عبر main thread.
- **Lifetime guard**: لا dialog على dead root.
- **Deterministic ordering** على GUI thread.
- **Fail-closed**: لو الـ root مَيت، silent log → no crash.
- **Single-point-of-control**: كل dialogs من ملف واحد.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- `sip.isdeleted` (Qt-specific).
- `QTimer.singleShot(0, ...)` للـ marshalling.
- `set_root` كـ module-level state — قد يَكون dependency injection في framework آخر.

### 9.3 الـ open questions للـ future
- هل dialogs يَجب أن تَكون queue-based لتَجنّب stacking؟
- هل error reporting يَجب أن يَكون merged مع Sentry / observability layer؟
- هل modal dialogs مَكان مناسب أم non-modal toast pattern أوسع؟
