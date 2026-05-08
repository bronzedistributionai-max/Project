# 11 — Main Window (redesign)

## 1. الغرض

`ui/redesign/main_window.py` (2,891 سطر) — **النافذة الرئيسية** للتطبيق. أكبر ملف UI. تَجمع: tabs، scope switching، table، toolbar، actions، notifications banners.

## 2. الفكرة الأساسية

> "Main dashboard — Glassmorphism Light redesign. Cases table + filtering + commands + auto-refresh."

**ليست QMainWindow**. هي plain class تَستلم الـ root QMainWindow (من main.py) وتَبني UI كـ central widget. نفس الـ pattern مثل الـ legacy MainWindow.

## 3. السلوكيات الموجودة

### 3.1 الـ Composition

- `_BackgroundWidget` — diagonal gradient + decorative blobs (paintEvent custom).
- `_StatCard` — stat cards (Expired، Danger، Warning، Safe).
- `SidebarDrawer` (من sidebar.py) — navigation drawer.
- `TableCard` (من table_widget.py) — الـ data table.
- search input، filter combo، toolbar.
- alert banners (circuit breaker، daily reset failure).

### 3.2 الـ Events المُسْتَهْلَكة

```
SETTINGS_CHANGED       → reload_colors
CASE_UPDATED           → reload_table + toast
CASE_ADDED             → reload_table + toast
CASE_DELETED           → reload_table + toast
CASE_RESTORED          → reload_table + toast (error.md #27)
IMPORT_COMPLETED       → reload_table + reload_columns + toast
COLUMNS_CHANGED        → reload_columns + reload_table
CIRCUIT_BREAKER_OPENED → show alert banner
CIRCUIT_BREAKER_CLOSED → hide alert banner
DAILY_RESET_FAILED     → show DB warning banner
DAILY_RESET_OK         → hide DB warning banner
STATUSES_CHANGED       → refresh status filter dropdown
FORCE_RESYNC           → reload everything
```

### 3.3 Scope tabs

tab bar بـ 2 tabs: "Trademarks" و "Legal Cases" (renamed من Legal TM).
- click → `app_state.set_active_scope(scope)` → publish `Events.SCOPE_CHANGED`.
- main_window subscriber على `SCOPE_CHANGED` → reload_columns + reload_table.

### 3.4 Search + filters

- search input (FTS-aware).
- Status combo.
- Country filter.
- Date range.
- Per-column filter popups (FilterPopup).

### 3.5 Stat cards (clickable)

كل card:
- click → فلتر table بـ deadline_status المُقابل.
- count يَتحَدَّث على كل reload.

### 3.6 Toolbar actions

- "+ Add Case" → RecordForm (add mode).
- "Import" → ImportWindow.
- "Export" → file picker → `excel_exporter`.
- "Settings" → SettingsWindow.
- "History" → HistoryWindow (mode='all').
- "Today's Edits" → HistoryWindow (mode='today').
- Hamburger button → SidebarDrawer.

### 3.7 Per-row actions

في Table، كل row:
- click → RecordForm (edit mode).
- right-click → context menu (Edit، Delete، History، Copy ID، Open Files Folder).

### 3.8 Toasts on data changes

`UndoToast` بعد delete (عبر `common_actions.confirm_and_delete`).
لـ updates / additions: subtle animation feedback (لا toast modal).

### 3.9 Circuit breaker awareness

عند CIRCUIT_BREAKER_OPENED:
- alert banner مرئي ("Server is unreachable. Retrying...").
- toolbar actions disabled (Insert/Edit/Delete) — read-only mode.

عند CIRCUIT_BREAKER_CLOSED:
- banner مَخفي.
- actions re-enabled.

### 3.10 Daily reset banner

عند DAILY_RESET_FAILED:
- yellow banner "Daily reset failed. Notifications may be unreliable today."
- يَختفي على DAILY_RESET_OK.

## 4. القواعد والضمانات

### 4.1 Scope-aware everywhere
كل query/widget يَستخدم `app_state.get_active_scope()`. لو نَسي مكان واحد، rows من scope مختلفة تَتسرَّب.

### 4.2 Auto-refresh loop
ليس polling. event_bus يُحَفِّز refresh عند data changes. event_bus subscription managed by BaseWindow contract.

### 4.3 Read-only mode تحت circuit breaker
client mode عند server unreachable:
- toolbar disabled.
- read-only fallback (cached data).
- alert banner واضح للمستخدم.

### 4.4 Disabled tray during shutdown
`_shutting_down` flag — لو close mid-action، new actions تُتَجاهَل.

### 4.5 stat card counts من _build_enriched_cases
`days_remaining` + `deadline_status` يُحْسَبان في cases_db (`_build_enriched_cases`). main_window يَعد فقط بحسب status.

## 5. الحالات الخاصة والـ edge cases

### 5.1 No essential mapping
لو user يَحذف `deadline` essential role، الـ stat cards تَعرض 0 لكل deadline statuses (لا crash).

### 5.2 client mode + RPC slow
reload_table قد يَأخذ ثوانٍ. لا spinner واضح في كل path. (gap محتمل)

### 5.3 Two windows مفتوحتين
لو 2 instances من main_window (نظرياً)، event subscriptions متَعَدِّدة. لكن TabBar في window واحد، لذا rare.

### 5.4 imports وانقطاع mid-write
reload_table بعد import يَستهلك مع رسائل لـ "imported X new، Y updated". لو import partial-failure، الـ counts قد لا تَطابق UI.

### 5.5 large datasets
لو cases > 10K، table virtualization (في table_widget) يَعمل. main_window نفسها لا تَحمل كل rows في memory.

## 6. المشاكل أو التعقيدات

### 6.1 الحجم: 2,891 سطر
يَخلط:
- background painter.
- stat cards.
- toolbar actions.
- search + filters.
- table integration.
- toast/banner integration.
- import/export dispatch.
- settings/history dispatch.
- alert banners (circuit، daily reset).
- scope switching.

10+ مسؤوليات.

### 6.2 imports cases_db، history_db، file_manager مباشرة
كسر حدود واضح. UI ↔ Repository.

### 6.3 inline custom widgets
`_BackgroundWidget`، `_StatCard` — defined في نفس الملف. ليس مستقلاً.

### 6.4 scope synchronization race
عند `SCOPE_CHANGED`، table reloads. لكن لو import يَجري في scope آخر concurrent:
- import قد يَكتب في scope A.
- main_window يُعَيد load scope B → لا يَرى الـ rows.
- بعد import يَنتهي و IMPORT_COMPLETED يُنشَر، main_window يُعَيد load scope الحالي.
- لو user بَدَّل scope بسرعة، قد يَفوت refresh.

## 7. الكسور الحدودية

- `from modules import cases_db, history_db, file_manager` — UI → Repos.
- يُمكن أن يَستهلك `case_service` (موجود في record_form) لكن main_window يَتجاوز.
- circuit breaker awareness — UI يَستهلك Communication-layer events.

## 8. الدليل المختصر

- الملف: `ui/redesign/main_window.py` (2,891 سطر).
- Class: `MainWindow` (plain class، يَأخذ root parameter).
- Internal classes: `_BackgroundWidget(QWidget)`، `_StatCard(QFrame)`.
- Methods (high-level): `__init__`، `_build_ui`، `reload_table`، `reload_columns`، `reload_colors`، `_on_scope_changed`، `_on_search`، `_on_filter`، `_on_add`، `_on_edit`، `_on_delete`، `_on_import`، `_on_export`، `_on_settings`، `_on_history`، `cleanup`.
- Markers: error.md #27 (CASE_RESTORED)، Glassmorphism Light redesign.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Scope-aware everywhere**.
- **Event-driven refresh** (لا polling).
- **Read-only mode** تحت circuit breaker.
- **Alert banners** للـ system-wide events (daily reset failure).
- **Stat cards clickable** لـ deadline status filtering.
- **Per-row context menu** للـ rapid actions.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- 2,891 سطر في class واحد — split إلى components مستقلة.
- inline `_BackgroundWidget` / `_StatCard` — extract.
- direct `from modules import cases_db` — يَجب أن يَكون عبر service.
- `paintEvent` للـ background gradient — قد يَكون CSS أو SVG في framework آخر.

### 9.3 الـ open questions
- هل main_window يَجب أن تَنفَكّ إلى MVVM (View + ViewModel)؟
- spinner واضح أثناء RPC reads؟
- offline-first cache في client mode؟
- multi-tab design (multiple cases dashboards بنفس الـ window)؟
