# 30 — UI Layer Weaknesses

## 1. الغرض

ما يَجعَل الـ UI الحالية صعبة أو هشّة. هذا توصيف، لا وصفة. لا future design — فقط واقع.

## 2. الـ Coupling Issues (الأخطر)

### 2.1 UI ← Repository direct (7+ files)
- main_window، record_form، common_actions، settings_window، history_window، status_manager، import_window، filter_popup كلها تَستورد repos مباشرة.
- استبدال UI = إعادة كتابة كل DB calls.

### 2.2 client mode = monkey-patch sys.modules
- `_RemoteModule` يَحلّ محل modules ديناميكياً.
- timing-sensitive (proxy install قبل أي UI import).
- `from modules import X` في top-level UI = fragile.
- F-038 dataclass workaround needed.

### 2.3 UI يَملك صلاحيات schema (column_meta)
- `add_column` يَفعَل ALTER TABLE.
- لا layer يَفلتر.
- migrations الـ formal لا تَعرف عن changes.

### 2.4 UI يَلمس Engine lifecycle
- settings_window: `database.close_all()`، `database.restore_from_backup()`، `database.reopen()`.
- UI يُتولّى recovery orchestration.

### 2.5 main.py = orchestrator monolithic (3000+ سطر)
- 12 مسؤوليات.
- UI ↔ tray ↔ event_bus ↔ notifier ↔ first_run_dialog ↔ everything.

## 3. Code Structure Issues

### 3.1 Window monoliths
- main_window: 2,891 سطر.
- import_window: 2,537 سطر.
- table_widget: 1,879 سطر.
- settings_window: 1,484 سطر.
- import_issue_inspector: 1,403 سطر.
- record_form: 1,176 سطر.
- first_run_dialog: 1,117 سطر.

10+ مسؤوليات per file.

### 3.2 No MVVM separation
- view + state + behavior في class واحد.
- testing logic isolated صعب.
- لا automated UI tests.

### 3.3 inline custom widgets
- `_BackgroundWidget`، `_StatCard` في main_window.
- لا extraction → reuse صعب.

### 3.4 Lazy imports inconsistent
- بعض UI files top-level imports.
- أخرى lazy داخل دوال.
- لا convention صريحة.

### 3.5 Duplicate validation
- record_form `_validate_fields` UI-side.
- cases_db `_validate_case_fields` repo-side.
- DB CHECK constraints engine-side.
- 3 layers، potentially divergent rules.

### 3.6 inline QSS كثير
- duplicate مع `style_dark.qss` و `style_light.qss`.
- مصدر الحقيقة غير واضح.

### 3.7 Theme.py + redesign/styles.py = duplication
- 2 design token files.
- ACCENT vs BTN_PRIMARY (مَختلفان أم مَتطابقان؟).

## 4. UX Rough Edges

### 4.1 Pagination غائبة في history_window
- 500 records max، old records hidden.

### 4.2 Cell editing race في table_widget
- inline edit + concurrent CASE_UPDATED → editor loses content.

### 4.3 Distinct values query بطيء بدون indication
- filter_popup قد يَأخذ ثوانٍ.
- لا spinner.

### 4.4 record_form لا يُعَيَّد بناءه على COLUMNS_CHANGED
- form opens → admin changes columns → form stale.
- user يَجب يُغلق + يُعيد فتح.

### 4.5 UndoToast queue غائب
- multi-delete بسرعة → toasts overlapping.
- لا dedup أو stacking.

### 4.6 Import preview بدون row inspection
- counts فقط.
- user يَعتمد على trust.

### 4.7 Multi-correction undo في import inspector
- لا "undo last correction".
- re-typing فقط.

### 4.8 Sidebar items hardcoded
- لا user customization.

### 4.9 لا keyboard shortcuts unified
- سَكسة hocs (Ctrl+S في settings).
- لا map شامل.

### 4.10 Date detection heuristic قد يَخطئ
- median_year < 1970 = suspicious.
- legitimate historic data flagged.

### 4.11 Import cancellation UI freeze
- RPC slow → progress freeze قبل rollback يَكتمل.

### 4.12 attachment per-file feedback
- 5 files attach، 3 succeed، 2 fail → message واحدة.

### 4.13 stat cards assume 5 deadline statuses
- new status من user → sort order يَكسر.

### 4.14 column_meta drift في table
- column مَحذوف physically لكن metadata موجودة → empty cells silent.

### 4.15 IP address column في history غير عرضة (محتمل)
- v19 schema موجود لكن UI قد لا يَعرضها.

## 5. Security/Robustness Concerns

### 5.1 Discovery UDP بدون authentication
- spoofable trivially.
- F-012 يُخفّف SMB injection لكن discovery نفسها vulnerable.

### 5.2 try: ... except RuntimeError: pass overuse
- يَحمي من Qt crashes لكن قد يُخفي bugs.
- error log يَكون noisy.

### 5.3 module-level singletons
- `_root`، `_pause_count` globals.
- testing requires setup/teardown.

### 5.4 No automated UI tests
- manual Qt testing فقط.
- regression risks عالية على changes.

### 5.5 inline UNC string formatting
- `rf'\\{host}\TMFiles\...'` بدون path validation.
- host containing special chars قد يَفتح path traversal.

## 6. Concurrency Issues

### 6.1 Scope race في main_window
- fast scope switches → reload pipeline race.

### 6.2 Event ordering غير مَضمون
- `QTimer.singleShot(0, ...)` لا FIFO.
- CASE_UPDATED قبل CASE_DELETED on same case = wrong order possible.

### 6.3 Modal dialog stack
- 2 modals متَتالية بدون singleShot → ordering nondeterministic.

### 6.4 Double-publish duplication
- UI publishes events.
- data layer publishes (2026-04-23).
- absorbed visually but inconsistent ownership.

## 7. State Management Issues

### 7.1 In-window state lost on close
- filter selection، table page، sort order — all gone.
- user expects "remember where I was".

### 7.2 Multiple state ownership
- `app_state` (utils).
- `main.AppState` (Lifecycle).
- per-window internal.
- لا single source of truth.

### 7.3 _shutting_down في main.py، يُسْتَهلَك من UI
- coupling خفيف.
- UI يَعرف عن AppState في Lifecycle.

## 8. Cross-cutting Issues

### 8.1 Lazy imports = workaround للـ proxy install timing
- fragile pattern.
- لو developer جديد يُضيف top-level import → may break client mode silently.

### 8.2 Sentinel checks (sip.isdeleted، sip.delete)
- Qt-specific.
- إعادة بناء على framework آخر = إعادة كتابة من الصفر.

### 8.3 inline styles override global QSS sometimes
- `widget.setStyleSheet(...)` بعد global QSS apply.
- predictability degraded.

### 8.4 لا metrics/observability على UI performance
- render time؟ event handler latency؟ table reload duration؟
- لا data → diagnostics صعبة.

## 9. ملخّص

~40 weakness في 7 فئات. الأكثر إيلاماً:
1. **UI ← Repository coupling** (انهيار boundary).
2. **client mode monkey-patch** (fragile).
3. **Window monoliths** (testing + maintenance).
4. **Schema mutation من UI** (admin gaps).
5. **MVVM absent** (UI testing impossible).
6. **Multi-state ownership** (debugging hard).
7. **No automated UI tests** (regression risk).

الـ trade-off: UI الحالية حُقِّقت بسرعة، تَطوَّرت تحت ضغط user feedback، لكنها **production-hardened** عبر patches متَتالية. الـ technical debt واضح، لكن الـ behaviors load-bearing (تقرير 29) تَستحق الحفاظ.
