# 07 — Settings Window

## 1. الغرض

`ui/settings_window.py` (1,484 سطر) — لوحة الإعدادات الشاملة. أكبر window في الـ top-level (غير redesign). تَجمَع settings، colors، statuses، column manager، theme، startup، backup، restore.

## 2. الفكرة الأساسية

window موَحَّدة لكل ما يَخص "preferences + maintenance" — يُولَد **ديناميكياً** من `app_settings` table بحسب categories.

## 3. السلوكيات الموجودة

### 3.1 dynamic generation من app_settings

`_CATEGORIES = [('notifications', ...), ('colors', ...), ('system', ...)]`. لكل category:
- query على `app_settings WHERE category = ?`.
- توليد widget بحسب `input_type` (number / color / boolean / text).
- تَخزين الـ widget في `self._widgets[key]`.

### 3.2 Hidden keys

`_HIDDEN_KEYS = {LAST_RESET_DATE, FIRST_RUN}` — settings داخلية لا تَظهر للمستخدم.

### 3.3 Limits enforcement (UI-side)

`_LIMITS` dict:
- ALERT_THRESHOLD: (1, 365)
- DANGER_THRESHOLD: (1, 365)
- CHECK_INTERVAL: (1, 1440)
- MAX_BACKUPS: (1, 1_000_000)
- HISTORY_RETENTION_DAYS: (0, 36500)
- MAX_EXCEL_MB: (1, 500)
- IMPORT_BATCH_SIZE: (100, 10_000)

UI يَفرض الـ ranges قبل الـ save. الـ DB-side له clamping خاص (للـ DB timeouts مثلاً).

### 3.4 Dirty tracking + Ctrl+S

- `_is_dirty` flag.
- يُلتَقط من signal كل widget.
- close prompts لو dirty.
- `Ctrl+S` shortcut على save.

### 3.5 Long-running workers

- `_registry_worker` — startup registry (HKCU\Run) edits.
- `_backup_worker` — manual backup creation.

UI-15 FIX: closeEvent يَنتظر هؤلاء قبل تَدمير الـ window. بدون الانتظار، QThread يَفرغ slot في window نصف-مَدَمَّر، أو يَترك partial registry edit.

### 3.6 _is_window_alive helper

`win.isVisible()` في try/except — لو `RuntimeError` (C++ deleted) → False. يُسْتَخدَم للـ guards على callbacks asynchronous.

### 3.7 Embedded sub-managers

- زر "Manage Statuses" → يُفتَح `StatusManager` (`ui/status_manager.py`).
- "Manage Columns" → عبر settings → column_meta.
- "Restore from Backup" → file picker + `database.restore_from_backup`.

### 3.8 F-017 fix: _rebuild_ui via sip.delete

عند تَغيير major (مثلاً category structure)، الـ UI يُعَيَّد بناءه. `sip.delete()` يَضمن C++ cleanup صريح.

## 4. القواعد والضمانات

### 4.1 dirty prompt على close
لو `_is_dirty=True`، closeEvent يَعرض confirmation:
- Save & Close
- Discard
- Cancel

### 4.2 Worker drain على close (UI-15)
`_registry_worker` و `_backup_worker` يَجب يُنَتَهيا قبل تَدمير window. بدون ذلك:
- registry edit partial (HKCU\Run في حالة broken).
- backup file partial أو missing.

### 4.3 startup_manager sync
`_sync_startup_with_registry` على open: يَفحص HKCU\Run الفعلي ويَزامن مع الـ checkbox الـ UI.

### 4.4 SETTINGS_CHANGED event
بعد save، event_bus.publish(SETTINGS_CHANGED). other windows يُحَدّثون.

### 4.5 Color picker integration
`QColorDialog` للـ color settings. الـ value المَحفوظ هو `#RRGGBB` بـ validation hex.

## 5. الحالات الخاصة والـ edge cases

### 5.1 Theme change runtime
selecting theme من dropdown → `theme.apply_theme(name)` فوراً. لا restart.

### 5.2 invalid value في widget
`_LIMITS` clamping. لو user يكتب 0 لـ ALERT_THRESHOLD، يُضبط على 1.

### 5.3 column_meta widget integration
"Manage Columns" يَفتح dialog يَستخدم column_meta_db. تَغييرات تُحَفِّز `rebuild_dynamic_indexes` على DB.

### 5.4 Restore from backup
- file picker → `.db` files.
- confirmation dialog.
- `database.close_all()` ← قبل
- `database.restore_from_backup(path)` ← atomic
- لو نَجح: `database.reopen()` + restart hint
- لو فشل: error dialog، DB في حالته السابقة.

### 5.5 Backup creation
manual backup عبر QThread:
- `sqlite3.connect.backup` على temp file.
- integrity_check.
- atomic rename إلى `BACKUPS_DIR / manual_backup_<utc_stamp>.db`.

## 6. المشاكل أو التعقيدات

### 6.1 الحجم: 1,484 سطر
يَخلط:
- dynamic settings UI generation.
- color picker.
- backup/restore workflow.
- registry sync.
- column manager dispatch.
- statuses dispatch.
- theme switcher.

ربما 5+ مسؤوليات في window واحدة.

### 6.2 Widget type dispatch
`input_type` field في DB يُحَدِّد widget. لو type جديد، code يَحتاج تَحديث صريح.

### 6.3 Inline QSS كثير
كل widget styling عبر `setStyleSheet(theme.X_style())`. duplicates مَعَ `style_dark.qss`.

## 7. الكسور الحدودية

- يَستورد `from modules import database, settings_db` — UI ↔ Repository + Engine مباشرة.
- يَستورد `from utils import event_bus, helpers, startup_manager` — utilities (acceptable).
- يَستدعي `database.close_all()` و `database.restore_from_backup()` — UI يَلمس DB lifecycle.

> ملاحظة: settings_window يَتجاوز services لأن لا service-layer مَوْجودة. الـ UI يُتولّى orchestration.

## 8. الدليل المختصر

- الملف: `ui/settings_window.py` (1,484 سطر).
- Class: `SettingsWindow(BaseWindow)`.
- Helpers: `_is_window_alive`، `_build_category`، `_on_save`، `_on_close`، `_sync_startup_with_registry`، `_rebuild_ui`.
- Constants: `_HIDDEN_KEYS`، `_LIMITS`، `_CATEGORIES`.
- Markers: UI-15، F-017.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Dirty tracking** + prompt على close.
- **Worker drain** على close (لا leaked workers).
- **Limits enforcement** UI-side قبل DB.
- **SETTINGS_CHANGED event** بعد save.
- **Theme apply runtime** بدون restart.
- **dynamic settings generation** من DB metadata.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- `_widgets: dict[str, dict]` كـ widget registry — قد يَكون declarative form-binding في framework آخر.
- `sip.delete()` لـ rebuild — Qt-specific.
- خلط 5 مسؤوليات في window واحدة.
- inline QSS duplicates.

### 9.3 الـ open questions
- هل settings + statuses + columns + backup يُفَكَّك إلى windows أصغر؟
- هل dynamic settings generation يَستحق framework خاص (form generator)؟
- هل backup/restore يَنتمي إلى Lifecycle layer لا UI؟
