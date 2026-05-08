# 06 — Undo Toast Widget

## 1. الغرض

`ui/undo_toast.py` (166 سطر) — transient toast widget يَظهر في bottom-center للـ window لـ 10 ثوانٍ، مع زر Undo.

## 2. الفكرة الأساسية

Patch 1 (#20): بعد destructive action (delete، bulk delete)، user يَحتاج فرصة سريعة للتراجع بدون فتح dialog ثقيل. الـ toast = lightweight non-blocking.

> **مَقصود**: لا يَرِث من `BaseWindow`. السبب: toast يُغَطّي main window، لو يَحجز event_bus subscriptions أو pause notifications → سيُؤَثّر على main window مفتوح.

## 3. السلوكيات الموجودة

### 3.1 Lifecycle

```
UndoToast(parent, message, callback) → __init__
.show_at_bottom() → reposition + start dismiss timer
[Click Undo within 10s] → invoke callback → "Restored." linger 1.8s → dismiss
[Timeout 10s] → dismiss silently
[Parent destroyed] → preemptive dismiss
[Parent resized] → reposition to bottom-center
```

### 3.2 Self-managed lifecycle

- `WA_DeleteOnClose=True` → C++ object destroyed.
- `deleteLater` صريح في `_dismiss` لو حتى hide() فشل.
- caller لا يَحتاج cleanup صريح.

### 3.3 Reposition on resize (Snake.md 5.14)

`eventFilter` على parent:
- `QEvent.Type.Resize` → `_reposition`.
- min/max width pair (320 / 560) — يَتَكَيَّف مع width الـ parent.
- يَبقى في bottom-center مع 30px margin من bottom.

### 3.4 Parent destroyed handling (Snake.md 5.3)

`parent.destroyed.connect(self._on_parent_destroyed)`:
- لو parent يُغلَق قبل dismiss timer → toast dismiss فوراً.
- يَمنع "QTimer fires on dead C++ object" warning عند shutdown.

### 3.5 Undo invocation

```python
def _invoke_undo(cb):
    btn.setEnabled(False)         # prevent double-click
    dismiss_timer.stop()
    try: cb()                      # actual undo
    except Exception: label = "Undo failed: {exc}"
    QTimer.singleShot(_POST_UNDO_LINGER_MS=1800, _dismiss)
```

- زر مُعَطَّل بعد click واحد.
- timer يُلغى ليَمنع double-dismiss.
- "Restored." يَبقى مرئي 1.8s.

## 4. القواعد والضمانات

### 4.1 Self-dismissing
caller لا يَحتاج tracking. `WA_DeleteOnClose` + `deleteLater` صريح + dismiss timer = توست يُنَظِّف نفسه.

### 4.2 Snake.md 5.3 — `deleteLater` BEFORE `hide`
```python
def _dismiss():
    deleteLater()  # BEFORE hide
    hide()
```
لو parent مَيت، `hide()` يَرفع RuntimeError. الـ `deleteLater` قبلها يَضمن الـ Python wrapper مُعَلَّم للـ deletion حتى لو hide failed.

### 4.3 Snake.md 5.14 — min/max width (لا fixed)
`setMinimumWidth(320) + setMaximumWidth(560)`:
- toast يَتَكَيَّف مع window narrow.
- `setFixedWidth` كان clipping على screens صغيرة.

### 4.4 Undo callback تُعَرَّض في try/except

```python
try: cb()
except Exception:
    logger.exception(...)
    label = f"Undo failed: {exc}"
```

- callback failure لا يَكسر toast.
- user يَرى الفشل مكتوباً بدلاً من popup error.

## 5. الحالات الخاصة والـ edge cases

### 5.1 Parent is None
`show_at_bottom`:
- `parent is None` → `self.show()` بدون reposition.
- toast يَظهر بحجم default، موقع غير محسوب.

### 5.2 dismiss called twice
```python
try: timer.stop()
except RuntimeError: pass
try: deleteLater()
except RuntimeError: return
try: hide()
except RuntimeError: return
```
كل step مَحمي. double dismiss = no-op.

### 5.3 Reposition بعد parent destroy
`eventFilter` يَلتقط `Resize` على watched (parent). لو parent destroyed:
- `_reposition` يَستدعي `parent.width()` → RuntimeError → caught → return.

### 5.4 _DURATION_MS = 10_000
10 ثوانٍ default. لا قابل للتعديل عبر API. لو user كَتب fast، 10s قد لا تَكفي للـ visual notice.

## 6. المشاكل أو التعقيدات

### 6.1 لا queue لـ multiple toasts
لو user يَحذف 3 cases بسرعة، 3 toasts تُنشَأ overlapping. لا dedup، لا stacking ordering.

### 6.2 لا dismiss مَنطقي بعد Undo
بعد Undo نَجح، toast يَبقى 1.8s ثم يَختفي. لا cancel button أثناء الـ linger.

### 6.3 inline QSS
الـ styling مُكَتَّب inline في `setStyleSheet`. تَكرار للقيم من ui/theme.py.

## 7. الكسور الحدودية

- لا يَعرف عن repos أو services — clean.
- يَستورد `from PyQt6.QtCore import QEvent, QObject, Qt, QTimer` — Qt only.
- يَستورد `from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget` — Qt only.

## 8. الدليل المختصر

- الملف: `ui/undo_toast.py` (166 سطر).
- Class: `UndoToast(QFrame)`.
- Methods: `show_at_bottom`، `_invoke_undo`، `_dismiss`، `_on_parent_destroyed`، `eventFilter`، `_reposition`.
- Constants: `_DURATION_MS=10_000`، `_POST_UNDO_LINGER_MS=1_800`.
- Markers: Patch 1 (#20)، F-033 parallel، Snake.md 5.3، Snake.md 5.14.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Self-managed lifecycle**: caller لا يَحتاج cleanup صريح.
- **Parent-aware repositioning**: toast يَتبع parent على resize.
- **Preemptive dismiss على parent destroy**: لا QTimer warnings عند shutdown.
- **Failure-tolerant callback invocation**: undo failure = visible feedback، لا crash.
- **Double-click prevention** عبر button disable.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- `WA_DeleteOnClose` + `deleteLater` (Qt-specific).
- `eventFilter` للـ resize tracking — قد يَكون declarative parent binding في framework آخر.
- inline QSS — يَنتقل إلى design system شامل.
- `setParent` heuristics — قد يَكون component composition في framework آخر.

### 9.3 الـ open questions
- هل toast queue/stacking مطلوب؟
- هل الـ duration قابلة للتَخصيص per-action؟
- هل toast يَنتمي إلى UI primitives generic أم lifestyle component (UndoToast، InfoToast، WarningToast)؟
