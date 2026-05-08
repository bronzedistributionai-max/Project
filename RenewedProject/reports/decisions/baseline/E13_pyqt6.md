# E13 — PyQt6

## القَرار

**PyQt6 6.7+**

```toml
PyQt6 = ">=6.7,<7.0"
```

| العنصر | القيمة |
|---------|--------|
| License | GPL v3 / Commercial (Riverbank) |
| Qt version | يَتْبَع PyQt6 (Qt 6.7+) |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **PyQt6 6.7** (Q2 2024) أضاف Python 3.13 support.
- 6.7+ يَدعَم Qt 6.7 LTS.
- `<7.0` يَحمي من PyQt7 (لا يَوجد بَعد).

## الميزات المطلوبة

| الميزة | المرجع |
|---------|---------|
| `QApplication` | UI Blueprint §1 |
| `QMainWindow` | UI Blueprint §1561 |
| `QDialog` | UI Blueprint §3037 (Notification Dialog tripwire) |
| `QObject` | UI Blueprint §2745 |
| `QTimer` (single-shot + interval) | UI Architecture line 152 |
| `QMetaObject.invokeMethod(QueuedConnection)` | Cross-Cutting §3.1 line 90 (F-01 main-thread marshalling) |
| `pyqtSignal` للـ signal/slot | UI Blueprint §6 |
| `QTimer.singleShot(0, ...)` | UI Architecture line 152 (background → main thread) |
| `QSystemTrayIcon` | UI Blueprint §3006 (TrayDisplay) |
| `QMessageBox` | UI Blueprint §1354 |
| `QFileDialog` | UI Blueprint §6 |
| `QStyledItemDelegate` | للـ table widgets |

## ما هو ممنوع (UI Architecture §27.1)

- ❌ Replacing PyQt6.
- ❌ PyQt5 (legacy).
- ❌ PySide6 (different licensing model — LGPL، توافق api مع PyQt6 لكن النصوص في blueprint محدَّدَة بـ PyQt6).
- ❌ `from PyQt6` في `services/`, `database/`, `business_logic/`, `communication/server/` (UI-only import).

## CI Guards

```toml
# ruff custom rules
forbid `from PyQt6` في `src/services/**`
forbid `from PyQt6` في `src/database/**`
forbid `from PyQt6` في `src/business_logic/**`
forbid `from PyQt6` في `src/communication/server/**`
forbid `from PyQt6` في `src/ui/state/**`
forbid `from PyQt6` في `src/ui/actions/**`
forbid `from PyQt6` في `src/ui/contracts/**`
```

## License Note

PyQt6 مرخَّص **GPL v3** — التطبيق يَجِب أن يَكون GPL أَو commercial license من Riverbank. هذا قَرار **قانوني**، ليس تقني.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.
