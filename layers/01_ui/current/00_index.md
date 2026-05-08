# 00 — فهرس تقارير طبقة UI (الوضع الحالي)

> **حالة هذا المجلد**: توثيق طبقة UI كما هي مكتوبة الآن في المشروع.
> **المصدر الأول**: الكود الحالي (`Trademark/ui/` + `Trademark/ui/redesign/` + `Trademark/modules/tray.py`).
> **المنهج**: لكل ادعاء دليل من الكود — اسم دالة، اسم class، marker موثَّق.
> **القاعدة**: لا تخمين، لا افتراضات، لا future design.

---

## 1. نطاق الدراسة (Scope)

### 1.1 الملفات المؤكدة في الطبقة

| الملف | الأسطر | الدور المختصر |
|------|--------|----------------|
| `ui/base_window.py` | 357 | template لكل windows: subscribe/pause/cleanup |
| `ui/common_actions.py` | 305 | actions مشتركة بين windows (delete، undelete، إلخ) |
| `ui/dialog_service.py` | 165 | `set_root` + `show_error` + `show_success` thread-safe |
| `ui/first_run_dialog.py` | 1,117 | wizard أول-تشغيل |
| `ui/history_window.py` | 364 | عرض audit log |
| `ui/settings_window.py` | 1,484 | لوحة الإعدادات (settings + statuses + columns + theme) |
| `ui/status_manager.py` | 340 | إدارة status types من UI |
| `ui/theme.py` | 304 | ثوابت + load_theme_qss + apply_theme |
| `ui/undo_toast.py` | 166 | toast widget للـ Undo بعد delete |
| `ui/redesign/main_window.py` | 2,891 | النافذة الرئيسية — أكبر ملف UI |
| `ui/redesign/import_window.py` | 2,537 | workflow الـ import |
| `ui/redesign/table_widget.py` | 1,879 | الجدول الديناميكي + cards |
| `ui/redesign/import_issue_inspector.py` | 1,403 | إصلاح fixable items |
| `ui/redesign/record_form.py` | 1,176 | نموذج إنشاء/تعديل قضية |
| `ui/redesign/styles.py` | 675 | design tokens + QSS helpers (redesign-specific) |
| `ui/redesign/sidebar.py` | 403 | sidebar drawer |
| `ui/redesign/filter_popup.py` | 392 | popup فلاتر للأعمدة |
| `ui/redesign/detail_window.py` | 387 | تفاصيل قضية من إشعار |
| `modules/tray.py` | 524 | system tray icon + menu (موقعه التاريخي في modules/) |

**الإجمالي**: 16,870 سطر — أكبر طبقة في المشروع.

### 1.2 ملاحظة على الموقع: tray.py

`modules/tray.py` يَنتمي **سلوكياً** لـ UI (system tray = user-facing surface)، لكنه يَقع تاريخياً في `modules/`. هذا **كسر حدود موقع** سيُوَثَّق في تقرير 26.

### 1.3 ملاحظة على `ui/redesign/`

المشروع يحتوي **مَسار UI واحد**: `ui/redesign/`. الـ legacy `ui/main_window.py` تم حذفه (F-007). الملفات في `ui/` على الـ top-level هي:
- **مَكوّنات مشتركة قديمة** (base_window، dialog_service، theme، common_actions، undo_toast).
- **windows ثانوية** (settings_window، history_window، first_run_dialog، status_manager).

`ui/redesign/` يحوي **النوافذ الجديدة الرئيسية** (main_window، import_window، table_widget، record_form، إلخ).

---

## 2. خريطة التقارير

التقارير منظَّمة على شكل بناء تصاعدي: من الأساسات (base classes، services) إلى المكوّنات إلى الـ behaviors والـ issues.

### القسم أ — الأسس والـ services المشتركة

| التقرير | المحتوى |
|---------|---------|
| [01_overview.md](01_overview.md) | نظرة كلية + هيكل + لماذا هذه الطبقة |
| [02_base_window.md](02_base_window.md) | `BaseWindow` template: events، notifications pause، cleanup |
| [03_dialog_service.md](03_dialog_service.md) | `show_error` / `show_success` + thread-safety + sip lifetime |
| [04_theme.md](04_theme.md) | design tokens + theme loading + per-machine local_settings |
| [05_common_actions.md](05_common_actions.md) | actions مشتركة بين windows |
| [06_undo_toast.md](06_undo_toast.md) | UndoToast widget + 30s window |

### القسم ب — Windows ثانوية

| التقرير | المحتوى |
|---------|---------|
| [07_settings_window.md](07_settings_window.md) | تبويبات الإعدادات + tab structure + per-tab behavior |
| [08_history_window.md](08_history_window.md) | عرض audit log + filtering |
| [09_status_manager.md](09_status_manager.md) | CRUD لـ status_types من UI |
| [10_first_run_dialog.md](10_first_run_dialog.md) | wizard: standalone/server/client + invite codes |

### القسم ج — Redesign Core (النوافذ الرئيسية)

| التقرير | المحتوى |
|---------|---------|
| [11_main_window.md](11_main_window.md) | الـ 2,891 سطر: tabs، scope، table، toolbar، actions |
| [12_table_widget.md](12_table_widget.md) | TableCard: dynamic columns، per-cell render، filters |
| [13_record_form.md](13_record_form.md) | Insert/Edit form: fields، validation، attachments |
| [14_import_window.md](14_import_window.md) | Excel import workflow: stages، confirmations، progress |
| [15_import_issue_inspector.md](15_import_issue_inspector.md) | Fixable items inspector + bulk apply |
| [16_detail_window.md](16_detail_window.md) | عرض تفاصيل قضية من notification |
| [17_sidebar.md](17_sidebar.md) | SidebarDrawer (navigation) |
| [18_filter_popup.md](18_filter_popup.md) | per-column filter popup |
| [19_styles.md](19_styles.md) | redesign-specific tokens + QSS helpers |

### القسم د — System Integration

| التقرير | المحتوى |
|---------|---------|
| [20_tray.md](20_tray.md) | `modules/tray.py`: tray icon + actions menu |

### القسم هـ — Behavioral / Cross-cutting

| التقرير | المحتوى |
|---------|---------|
| [21_event_bus_integration.md](21_event_bus_integration.md) | Events التي يُنتجها/يَستهلكها UI، marshalling إلى main thread |
| [22_data_layer_consumption.md](22_data_layer_consumption.md) | UI ↔ Repos مباشرة، client-mode proxy contract |
| [23_qt_lifecycle_threading.md](23_qt_lifecycle_threading.md) | WA_DeleteOnClose، QTimer.singleShot، QThread workers، sip.isdeleted |
| [24_ui_state_scope_management.md](24_ui_state_scope_management.md) | active scope، notification pause counter، global root reference |

### القسم و — Consumers + Issues + Summary

| التقرير | المحتوى |
|---------|---------|
| [25_consumers.md](25_consumers.md) | من يَستهلك UI: `main.py`، `notifier`، `tray`، `event_bus` callbacks |
| [26_boundary_violations.md](26_boundary_violations.md) | كسور الحدود الواضحة (UI ← Repos مباشرة، tray في modules/، إلخ) |
| [27_known_issues_active.md](27_known_issues_active.md) | KNOWN LIMITATIONs، TODOs، TRIPWIREs، gaps |
| [28_known_issues_fixed.md](28_known_issues_fixed.md) | bugs تاريخية (M-N، F-NNN، ME-N، إلخ) |
| [29_strengths.md](29_strengths.md) | نقاط القوة في الطبقة الحالية |
| [30_weaknesses.md](30_weaknesses.md) | نقاط الضعف الجوهرية |
| [31_ui_current_preservation_summary.md](31_ui_current_preservation_summary.md) | **Preservation Summary + Closure Note** — اقرأ أولاً قبل كتابة `future/` |

---

## 3. ترتيب القراءة المقترح

### للقارئ الذي يريد فهماً كاملاً
01 → 31 بالترتيب.

### للقارئ الذي يبحث عن مشكلة محددة
- **"كيف يعمل event flow في UI؟"** → 02 + 21.
- **"لماذا UI يَستورد cases_db مباشرة؟"** → 22 + 26.
- **"كيف تَتَزامَن النوافذ مع Qt lifecycle؟"** → 23.
- **"ما الذي يَحدث عند تَغيير scope؟"** → 24.
- **"كيف يَعمل import workflow؟"** → 14 + 15.

### للقارئ الذي يَكتب `future/`
**ابدأ بـ 31** (Preservation Summary + Closure Note).
ثم: 30 (weaknesses) → 29 (strengths) → 26 (boundary violations) → 21-24 (behavioral).
كمراجع تفصيلية: 02-20 حسب الحاجة.

---

## 4. اصطلاحات التوثيق

- **روابط للكود**: `main_window.py:42` (clickable).
- **أسماء حرفية**: `code style` للـ classes/functions/events.
- **Markers الموجودة في الكود**:
  - `M-N` / `M-NN` — Module/Maintenance fix marker.
  - `ME-N` — Memory/lifetime fix marker.
  - `F-NNN` — General fix marker.
  - `Batch NN / Snake.md X.Y` — batched cleanup references.
  - `Patch 1, #N` — patch series.
- **التنويه**: ما لم يُفحَص بدقة يُسَمَّى "غير محسوم" أو "يحتاج تحقّق".

---

## 5. حالة التقارير

تم إنشاء تقارير `01_ui/current/` من **00 إلى 31** (32 ملفاً، يَغطّي ~16,870 سطر من UI code).

**الحالة**: مسودة مكتملة مبدئياً — بانتظار اعتماد المستخدم بعد قراءة `31_ui_current_preservation_summary.md` (Closure Note).

> `UI/future` خارج النطاق — لا يُبدَأ قبل الاعتماد الرسمي للـ Closure.

---

## 6. ما لا يدخل في هذا المجلد

- **future/**: التصميم المستقبلي للـ UI — مكانه `01_ui/future/`، يأتي **بعد** الإغلاق الرسمي لـ current/.
- **قرارات تقنية مستقبلية** (Qt 7، web UI، إلخ): لا تدخل هنا.
- **refactor proposals**: current/ يَصف الواقع، لا يُوصي بتَغيير.

---

## 7. الـ Gaps المُتَوَقَّعة (سَتُسَجَّل صراحة في 31)

- بعض الـ UI handlers الفردية (slot functions) لن تُغَطَّى بالتفصيل — فقط أنماطها.
- اختبارات الـ UI (Qt manual testing) غير موثَّقة.
- بعض الـ inline QSS rules لن تُفَصَّل — تُغَطَّى نمطياً في 04 و 19.

---

> هذا الفهرس قابل للتحديث عند ظهور تقارير فرعية.
