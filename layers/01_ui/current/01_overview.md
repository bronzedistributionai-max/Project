# 01 — UI Layer: نظرة عامة

## 1. الغرض

صورة كلية لطبقة UI قبل التَفصيل. القارئ يَخرج فاهماً: ما الذي تَحويه الطبقة، كيف تَترتَّب مكوّناتها، أين تَتشابك مع طبقات أخرى، وأين تَتَعَقَّد.

---

## 2. الفكرة الأساسية

طبقة UI = **كل ما يَراه المستخدم ويَتفاعل معه**:
- نوافذ Qt (QDialog، QMainWindow).
- system tray icon.
- dialogs الـ error/success/confirmation.
- toast notifications.

البناء يَستخدم **PyQt6**. النَموذج: NetWindow Per Feature — كل feature أساسية لها window مُسْتَقِل (main، settings، history، import، إلخ).

---

## 3. السلوكيات الموجودة (high-level)

### 3.1 ما تَفعَله UI الحالية

- تُعَرض قائمة القضايا في جدول ديناميكي مع فلاتر.
- تَسمَح للمستخدم بـ insert/edit/delete على القضايا (مع Undo).
- تُتيح تَغيير الـ scope (workspace) بين trademarks/law.
- تُجري workflow لـ import Excel مع validation/correction/confirmation.
- تَعرض audit log + sent notifications.
- تُتيح إدارة settings + statuses + columns + theme.
- تَعرض tray icon مع actions (open، settings، backup، quit، wizard).
- تَعرض إشعارات toast (Undo، success).
- تَعرض dialogs لـ errors/successes thread-safe.

### 3.2 ما لا تَفعَله UI الحالية (مَقصود)

- لا تَحوي business rules (deadline classification، threshold logic). هذه في `logic.py`.
- لا تَكتب SQL مباشرة (نَظرياً) — لكن **عملياً** تَستورد cases_db و history_db و file_manager (كسر حدود — تقرير 22).
- لا تُنفّذ import logic فعلياً — تَستدعي `import_validator` و `import_writer`.
- لا تَتَعامَل مع scheduling (notifications تُنشَأ من scheduler عبر notifier).

---

## 4. القواعد والضمانات الكلية (تُفصَّل في تقاريرها)

### 4.1 BaseWindow contract
كل window يَرِث من `BaseWindow` يَحصل على:
1. **automatic event subscribe/unsubscribe** على open/close.
2. **pause/resume notifications** عبر app_state counter (مع counter لتَدعم windows متعددة).
3. **deterministic cleanup** على X أو close: unsubscribe → resume → close.
4. **WA_DeleteOnClose** — الـ C++ object يُدَمَّر فوراً عند close (ME-2).

### 4.2 Single global root reference
`dialog_service.set_root()` يُسَجَّل مرة واحدة في `main.py`. كل dialog يُسْتَخدَم هذا الـ root كـ parent. ينتج عنه:
- تنسيق الـ z-order.
- حماية ضد C++ deletion عبر `sip.isdeleted` (M-10).

### 4.3 Thread-safety pattern
كل dialog/UI mutation من thread خارجي يَمرّ بـ `QTimer.singleShot(0, ...)` للـ marshalling إلى main thread. الاستثناء: **إذا** الـ caller على GUI thread → call مباشر (Batch 09 / Snake.md 5.16) لـ deterministic ordering.

### 4.4 Theme = per-machine (not shared DB)
`get_saved_theme()` يَقرأ من `local_settings.json` أولاً، ثم `app_settings` كـ fallback. السبب (Step 19 / Component E): theme preference خاص بكل PC، يَنبغي ألاّ يَنتشر عبر shared DB.

### 4.5 Scope-aware UI
`main_window` و `import_window` و `record_form` و `table_widget` و `filter_popup` كلها تَستخدم `app_state.get_active_scope()` لتَحديد:
- أي مجموعة rows تُعرَض.
- أي column_meta تُسْتَخدَم لـ headers.
- أي whitelist يُطَبَّق على الـ writes.

### 4.6 Dynamic columns
الـ UI يَبني الجدول من `column_meta_db.get_all(scope)` ديناميكياً — لا columns ثابتة في الـ code.

---

## 5. الهيكل المعماري الحالي

```
┌─────────────────────────────────────────────────────────────────────┐
│                     PyQt6 application + QApplication                │
│                                                                       │
│  Root (QMainWindow от main.py) ── _RootWindow                        │
│       │                                                               │
│       ├── tray (system tray icon)                                     │
│       │                                                               │
│       └── MainWindow (ui/redesign/main_window.py)                     │
│              │                                                         │
│              ├── SidebarDrawer (ui/redesign/sidebar.py)               │
│              ├── TableCard (ui/redesign/table_widget.py)              │
│              │      └── FilterPopup (ui/redesign/filter_popup.py)     │
│              │                                                         │
│              ├── opens: RecordForm (record_form.py)                   │
│              ├── opens: ImportWindow (import_window.py)               │
│              │      └── opens: ImportIssueInspector                    │
│              ├── opens: SettingsWindow (settings_window.py)           │
│              ├── opens: HistoryWindow (history_window.py)             │
│              ├── opens: StatusManagerWindow (status_manager.py)       │
│              └── opens: DetailWindow (detail_window.py) — from notif. │
│                                                                       │
│  FirstRunDialog (first_run_dialog.py) — opened from main.py          │
│                                                                       │
│  All windows ── inherit from ── BaseWindow (ui/base_window.py)        │
│                                                                       │
│  Cross-cutting:                                                       │
│    • dialog_service (errors / successes)                              │
│    • theme (load_theme_qss + apply_theme)                             │
│    • undo_toast (UndoToast widget)                                    │
│    • common_actions (delete، undelete، edit، إلخ — shared callbacks)  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 6. الاعتمادات على طبقات أخرى

(تُفَصَّل في تقريري 22 و 26)

| تَستهلك من | الغرض | حالة الحدود |
|----------|------|---------------|
| `modules.cases_db` | CRUD على cases | ⚠️ كسر حدود (UI ← Repository مباشرة) |
| `modules.history_db` | audit log read | ⚠️ كسر حدود |
| `modules.file_manager` | attachments | ⚠️ كسر حدود |
| `modules.column_meta_db` | dynamic columns | ⚠️ كسر حدود |
| `modules.settings_db` | settings read/write | ⚠️ كسر حدود |
| `modules.status_db` | status_types CRUD | ⚠️ كسر حدود |
| `modules.mapping_db` | Excel column mappings | ⚠️ كسر حدود |
| `modules.import_validator` | import flow | acceptable (UI ← Service) |
| `modules.import_writer` | import flow | acceptable |
| `utils.event_bus` | events | acceptable (cross-cutting) |
| `utils.app_state` | global state (scope، pause counter) | acceptable |
| `utils.app_config` | wizard reads/writes config | acceptable |
| `utils.deadline_status` | classify badges | acceptable |
| `utils.exceptions` | exception types | acceptable |
| `utils.setting_keys` | event/key constants | acceptable |
| `utils.date_utils` | date parsing/formatting | acceptable |
| `utils.column_names` | sanitize | acceptable |
| `utils.helpers` | BASE_DIR | acceptable |
| `utils.local_settings` | theme persistence | acceptable |
| `utils.rpc_types` | dataclasses (FileSpec، SaveResult، ImportReport، WarningItem) | acceptable |

> **القاعدة الكسر الواضحة**: UI يَجب أن يَتحدّث مع **Application Services**، ليس مع Repositories مباشرة. الواقع الحالي يَتجاوز هذا في 7 أماكن. تُفَصَّل في 22 و 26.

---

## 7. ما يَجعَل هذه الطبقة معقّدة

### 7.1 الحجم
- `main_window.py` 2,891 سطر = أكبر window.
- `import_window.py` 2,537 سطر = workflow كبير.
- `table_widget.py` 1,879 سطر = جدول ديناميكي مع cell rendering معقّد.
- مجموع redesign 11,743 سطر، مجموع طبقة 16,870.

### 7.2 الـ Multiple paths لنفس الـ feature
- delete: عبر `cases_db.delete_case` مباشرة في بعض الأماكن، عبر `common_actions.delete_case_with_confirmation` في أماكن أخرى.
- audit: عبر `history_db.log` لكن أيضاً comments في import_writer تَكتب history_log SQL مباشرة.

### 7.3 الـ Lazy imports للـ Workaround
كثير من الـ imports في UI lazy (داخل دوال)، ليس top-level. السبب: تَجنّب circular imports + توافُق مع client mode (`_RemoteModule` proxy install).

### 7.4 Qt lifetime quirks
- `WA_DeleteOnClose` (ME-2) لـ deterministic teardown.
- `sip.isdeleted` للـ guard ضد C++ deletion (M-10).
- `setParent(None)` في بعض paths.
- `destroyed.connect(lambda: setattr(_app, '_xxx', None))` لتنظيف الـ ref في AppState.

### 7.5 Scope-awareness يَنتشر
كل query/write/render في UI يَلتقط `app_state.get_active_scope()` — لو نَسي مكان واحد، rows من scope مختلفة تَتسرَّب أو تَختفي.

### 7.6 Dynamic columns يَجعَل الـ UI متَكَيِّفاً
الـ table headers + filter_popup + record_form + import_window كلها تُعَيَّد بناءها عند تَغيير column_meta. التَزامُن مع `STATUSES_CHANGED`، `CASE_ADDED`، `CASE_UPDATED`، `CASE_DELETED`، `FORCE_RESYNC` events.

### 7.7 Client mode = monkey-patch
`api_client._RemoteModule` يَحلّ محل `sys.modules['modules.cases_db']` (إلخ). لو UI يَستورد `from modules import cases_db` قبل الـ proxy install، يَحصل على real module → DB calls تَفشل في client mode. الـ `_install_rpc_proxies_if_client` في `main.py` module-load time يَحلّ هذا.

---

## 8. خلاصة الـ behaviors load-bearing (لا تتنازل)

(تُفَصَّل في 31)

1. **BaseWindow contract**: subscribe/pause/cleanup automatic.
2. **Thread-safety**: کل UI mutation عبر main thread.
3. **Per-machine theme**: لا يَنتشر عبر shared DB.
4. **Scope-aware everything**: scope يُلتَقط في كل query/write.
5. **Undo window للـ destructive actions**: 30 يوم، يُعرَض كـ toast.
6. **Confirmation للـ destructive actions**: dialog قبل delete.
7. **Notification pause** أثناء editing windows: counter-based.
8. **Dynamic column handling**: UI يُعَيَّد بناءه عند schema changes.

---

## 9. ما لا يحويه هذا التقرير

- تَفاصيل أي window فردي (تَقاريرها 02-20).
- Bugs تاريخية (28).
- نقاط القوة والضعف (29، 30).
- الـ Preservation Summary (31).
- التصميم المستقبلي (مكانه `01_ui/future/`).

---

## 10. ترتيب القراءة الموصى به للتعمّق

من هذا التقرير:
- إذا تريد فهم الـ **base classes**: 02 → 03 → 04 → 05 → 06.
- إذا تريد فهم الـ **windows الثانوية**: 07-10.
- إذا تريد فهم الـ **النوافذ الرئيسية**: 11 (start)، ثم 12-19.
- إذا تريد فهم **tray** (modules/ موقع تاريخي): 20.
- إذا تريد **behaviors عبر windows**: 21-24.
- إذا تريد **issues + summary**: 26-31.
