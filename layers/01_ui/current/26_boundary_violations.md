# 26 — Boundary Violations (UI Layer)

## 1. الغرض

تَجميع كل كسور الحدود التي تَخص UI، بحسب اتجاه + خطورة.

## 2. الفكرة الأساسية

`IDEA.md` + `00_INITIAL_LAYER_MAP.md` يُحَدِّدان الـ UI كـ:
> "تعرض ما يصلها للمستخدم، وتلتقط مدخلاته."
> "ما لا تفعله: حساب قواعد العمل، تخزين مباشر، أو اتصال مباشر بقاعدة البيانات أو الشبكة خارج العقود المحددة."

الواقع الحالي يُخالف كثيراً.

## 3. الكسور المُكتَشَفة

### 3.1 UI → Repository مباشرة (الكسر الأكبر)

موَثَّق في تقرير 22. 7+ ملفات UI تَستورد:
- `cases_db`، `history_db`، `column_meta_db`، `settings_db`، `status_db`، `mapping_db`، `file_manager`.

**الخطورة**: عالية.
- UI يَعرف عن schema.
- استبدال UI = إعادة كتابة كل DB calls.
- client mode يَعتمد على monkey-patch (`_RemoteModule`).

**الحد المتوقع حسب خريطة الطبقات**: UI لا يَتعامل مباشرة مع Repositories. شكل الـ مَدخل التطبيقي (service / facade / آخر) **مرشح للحسم في `01_ui/future/` بالتوافق مع طبقة Services**.

### 3.2 UI يَستدعي Engine lifecycle

`ui/settings_window.py`:
- `database.close_all()` (قبل restore).
- `database.restore_from_backup(path)`.
- `database.reopen()` (بعد rollback).

**الخطورة**: متوسطة-عالية.
- UI يَلمس Engine lifecycle.
- لو restore فشل، UI يَتولّى recovery.

**الحد المتوقع**: maintenance operations (backup/restore/close) خلف عقد عملياتي. الشكل التنفيذي **مرشح للحسم في future/**.

### 3.3 UI يُغَيِّر Schema (column_meta)

`ui/redesign/import_window.py`، `ui/settings_window.py`:
- `column_meta_db.add_column(...)` ← ALTER TABLE!
- `column_meta_db.set_essential_role(...)`.
- `column_meta_db.delete_column(...)`.

**الخطورة**: عالية.
- UI يَملك صلاحيات DDL.
- لا layer يَفلتر.

**الحد المتوقع**: schema mutation = عملية محكومة بصلاحية، ليست متاحة لكل user flow. الشكل التنفيذي **مرشح للحسم في future/**.

### 3.4 UI يَكتب history_log مباشرة

`ui/common_actions.py`، `ui/redesign/record_form.py`:
- `history_db.log(...)` بعد كل CRUD.

**الخطورة**: متوسطة.
- بعد DB-05 fix (audit row في نفس tx)، الـ external log redundant.
- yet kept "to avoid churning".

**الحد المتوقع**: audit ownership = Repository (data side). DB-05 يُمَثِّل هذا في الـ delete path. UI/future **مرشح** ألاّ يُكَرِّر audit logging — لكن الشكل التنفيذي يُحسم في future/.

### 3.5 UI يَتجاوز case_service

`ui/redesign/record_form.py`:
- يَستورد `from modules import case_service, cases_db`.
- inline edits → cases_db مباشرة (تَجاوز service).
- attachments → file_manager (تَجاوز service).

**الخطورة**: متوسطة.
- duplication.
- service yet partial — لا يُغطي كل use cases.

**الحد المتوقع**: UI flow عبر مَدخل تطبيقي موَحَّد. الـ case_service الحالي يُمَثّل بداية، لكن **شكل الـ service boundary النهائي مرشح للحسم في future/** بالتوافق مع طبقة Services.

### 3.6 UI يَعرف عن `_RemoteModule` proxy timing

`main.py:_install_rpc_proxies_if_client` يُثَبِّت قبل أي UI import. UI implicit dependency على هذا الترتيب.

`from modules import cases_db` في top-level UI:
- لو module-load قبل proxy install → real module.
- safer pattern: lazy import داخل function.

**الخطورة**: متوسطة.
- timing-sensitive — fragile.
- F-038: dataclass imports من rpc_types للتجنّب.

**الحد المتوقع**: client/server mode transparent بدون runtime mutation للـ imports. آلية الـ transparency **مرشحة للحسم في future/** بالتوافق مع طبقة Communication.

### 3.7 main.py يَلمس `_RootWindow` widget tree

`main.py:_RootWindow.closeEvent` يَستدعي `main_window.cleanup()` directly.

**الخطورة**: منخفضة.
- _RootWindow في main.py، ليس في ui/.
- coupling محدود.

### 3.8 UI يَستهلك Communication-layer events

`main_window` يَستجيب لـ `CIRCUIT_BREAKER_OPENED/CLOSED` (من server_watchdog/api_client).
`tray` نفس الشيء.

**الخطورة**: منخفضة.
- events موَحَّدة عبر event_bus.
- UI لا يَعرف عن api_client مباشرة.
- acceptable cross-cutting.

### 3.9 modules/tray.py في modules/ ليس ui/

موقع تاريخي. tray = UI surface سلوكياً.

**الخطورة**: منخفضة (cosmetic).
- imports من `utils.event_bus` only.
- لا أثر functional.

**الحد المتوقع**: مَوقع الملف يَعكس مسؤوليته (tray = UI). مَوقع الـ folder structure النهائي **مرشح للحسم في future/**.

### 3.10 UI publishes events التي data layer يَجب أن تُنشرها

موَثَّق في تقرير 21:
- 2026-04-23: `cases_db.batch_update_field` و `delete_cases_batch` تنشر events من data layer.
- لكن `record_form` و `common_actions` ما زالت تنشر في بعض paths.

**الخطورة**: متوسطة.
- duplicate events absorbed visually.
- inconsistent ownership.

**الحد المتوقع**: ownership واضح للـ events بعد commit. التَوزيع النهائي للـ ownership **مرشح للحسم في future/**.

## 4. الكسور الذاتية (UI ← UI)

### 4.1 main_window يَستورد internal sub-widgets
`from ui.redesign.sidebar import SidebarDrawer`، `from ui.redesign.table_widget import TableCard`.

**الخطورة**: لا — internal composition acceptable.

### 4.2 BaseWindow consumed by all child windows
strong coupling لكنه intentional (template pattern).

**الخطورة**: لا.

## 5. تَلَخُّص الجدول

| الكسر | الاتجاه | الخطورة | تقرير | الحالة في future/ |
|-------|---------|---------|------|---------------------|
| UI → Repository | معكوس | عالية | 22 | مرشح للحسم — وسيط تطبيقي |
| UI → Engine lifecycle | UI تُجاوز Service | متوسطة-عالية | 07 | مرشح للحسم — maintenance operations contract |
| UI → Schema mutation | UI يَملك DDL | عالية | 26 §3.3 | مرشح للحسم — permission-gated API |
| UI → history_log direct | duplicate | متوسطة | 05 | مرشح — audit ownership بحسب Database/future |
| UI تَتجاوز case_service | inconsistent | متوسطة | 13 | مرشح — UI ↔ Services بحسب future contract |
| `_RemoteModule` timing | fragile | متوسطة | 22 | مرشح — Communication/future يَحُسم |
| main.py ← _RootWindow → main_window | مَحدود | منخفضة | 25 | acceptable |
| Communication events في UI | acceptable | منخفضة | 21 | acceptable cross-cutting |
| tray في modules/ | موقع تاريخي | منخفضة | 20 | مرشح — folder structure بحسب future |
| UI publishes data events | duplicate | متوسطة | 21 | مرشح — event ownership بحسب future |

## 6. الجدير بالملاحظة

### 6.1 UI لا تَكسر boundaries في 3 مَواضع clean
- `dialog_service` لا يَعرف عن repos.
- `theme` و `styles` (almost — ما عدا local_settings + settings_db للـ persistence).
- `BaseWindow` clean.
- `UndoToast` clean.
- `detail_window` clean (caller يُمَرِّر data).

### 6.2 الـ "fat coupling" مَحصور في:
- main_window (الأكبر).
- record_form.
- import_window (لكن يَستهلك service-layer functions).
- common_actions.
- settings_window.

### 6.3 الـ pattern الموحد للحل
Application Services layer كاملة، UI ↔ Service فقط.

## 7. ملاحظات للمستقبل

### 7.1 الكسور المُتوَقَّع معالجتها في `UI/future` (لا قرار pre-decided)

الكسور أعلاه مُرَشَّحة للحَسم عند كتابة `01_ui/future/` بـ التوافق مع:
- طبقة Services (الـ مَدخل التطبيقي).
- طبقة Database (audit ownership).
- طبقة Communication (client/server transparency).
- طبقة Configuration & Identity (permission gates للـ schema mutation).

الـ approach التنفيذي (Application Services، Hexagonal، Command Bus، آخر) **مَفتوح للنقاش** — `current/` يُحَدِّد الـ symptom، **لا يَفرض الـ remedy**.

### 7.2 ما يَنتقل سلوكياً (الضمانات، لا الشكل)
- All user-facing behaviors (Undo، confirmations، scope-aware، dynamic columns، etc.).
- Lock/cleanup/marshalling pattern (الـ guarantee، لا تَنفيذه الـ Qt-specific).
- Event-driven refresh pattern.

### 7.3 ما لا يَنتقل بشكله الحالي
- direct repo imports — يُسْتَبدَل بآلية مَدخل تطبيقي (الشكل مَفتوح).
- monkey-patch sys.modules — يُسْتَبدَل بآلية remoting transparent (الشكل مَفتوح).
- inline ALTER TABLE من UI — يُسْتَبدَل بـ permission-gated schema API (الشكل مَفتوح).
- مَوقع `tray.py` — folder structure مَفتوح للحسم.
