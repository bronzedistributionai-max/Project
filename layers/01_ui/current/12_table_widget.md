# 12 — Table Widget (TableCard)

## 1. الغرض

`ui/redesign/table_widget.py` (1,879 سطر) — الجدول الديناميكي الرئيسي. dynamic columns، pagination، sorting، inline editing، context menu، selection.

## 2. الفكرة الأساسية

ليس `QTableView`. **custom implementation** بـ scroll area + manual layout. السبب: Qt's table widgets كانت محدودة في الـ glassmorphism styling والـ pixel-perfect column widths.

## 3. السلوكيات الموجودة

### 3.1 Dynamic column rendering

columns تأتي من `column_meta_db.get_all(scope)`:
- per-row cells تُبنى بحسب column_type (text، date، integer، boolean).
- system columns مَحجوبة (`_NON_EDITABLE_COLS`): id، days_remaining، deadline_status، إلخ.
- virtual columns مُعَزَّزة من `_build_enriched_cases`: status_name، days_remaining، deadline_status.

### 3.2 Fixed pixel widths per column

`_col_pixel_width(col)`:
- per role (trademark_name، deadline، country، إلخ).
- per type (date column = ~120px، text = variable).
- horizontal scroll لو columns تَتجاوز visible.

### 3.3 Header + body sync

scroll area للـ body. header bar يُسَايِر horizontal scroll عبر signal connections.

### 3.4 Pagination

- top + bottom pagination bar.
- page_size combo (25 / 50 / 100 / 200).
- jump-to-page input.
- previous/next buttons.

### 3.5 Sorting

- click على column header → sort ascending.
- click ثاني → descending.
- click ثالث → unsorted (default order).
- Status column: custom sort `_STATUS_SORT_ORDER = {Expired:0, Danger:1, Warning:2, Safe:3, N/A:4}`.

### 3.6 Selection

- per-row checkbox.
- "select all" checkbox في header.
- shift-click للـ range selection.
- "selected count" badge.

### 3.7 Bulk actions toolbar (يَظهر عند selection)

- Bulk Delete.
- Bulk Status Change.
- Bulk Apply Field.
- Export Selected.

### 3.8 Inline editing

double-click على cell → editor inline. على blur:
- validate.
- update DB عبر cases_db.
- publish CASE_UPDATED.
- on conflict (OCC version mismatch) → revert + toast "Edited externally — refresh".

### 3.9 Row tinting by status

`_get_row_status_tint()` — cached colors بـ alpha=30 (subtle).
- EXPIRED: red tint.
- DANGER: orange tint.
- WARNING: yellow tint.
- SAFE: green tint.
- N/A: no tint.

`invalidate_row_tint_cache()` على SETTINGS_CHANGED (user-customized colors).

### 3.10 Context menu (per row)

- Edit.
- Delete.
- View History.
- Copy ID.
- Open Files Folder.
- Open in External Editor (لو attachment).

### 3.11 Filter popups (per column header)

- click filter icon في header → `FilterPopup` (filter_popup.py).
- per-column distinct values + checkboxes.
- date columns: range picker.
- "Apply" → publish filter to main_window → reload.

### 3.12 Font size scaling

A- / A+ buttons → `font_size` يَتغيَّر from `_MIN_FONT_SIZE=9` to `_MAX_FONT_SIZE=22`.
- row + header height يَتَكَيَّف:
  - `_row_height(font) = max(48, font*3+9)`
  - `_header_height(font) = max(38, font*2+12)`

## 4. القواعد والضمانات

### 4.1 Pixel-perfect width contract
- header cell width = body cell width = `_col_pixel_width`.
- horizontal scroll synchronized.
- لو widths drift → header column لا يَطابق body cells visually.

### 4.2 OCC على inline edits
كل cell edit يُمَرِّر `original_version`. لو DB version أحدث → conflict.

### 4.3 Tint cache invalidation
بعد user يُغَيِّر status colors (في SettingsWindow → Colors)، tint cache must invalidate. event_bus → `invalidate_row_tint_cache`.

### 4.4 Status sort order intentional
Expired at top (most urgent). N/A at bottom. لا alphabetical على status name.

### 4.5 Lazy DeadlineStatus import
`_get_row_status_tint` lazy imports `DeadlineStatus`. السبب: avoid early circular import + frozen-PyInstaller initialization order.

## 5. الحالات الخاصة والـ edge cases

### 5.1 Empty result set
- empty state: icon + "No cases match filters".
- pagination hidden.
- bulk toolbar hidden.

### 5.2 Single column hidden
لو user يُخفي كل columns (visibility=0)، table فارغ visually. لا UI لـ "no visible columns".

### 5.3 column_meta drift
لو column_meta يَحوي column يَتم drop physically (column_meta refers to dropped column):
- `_safe_col` regex يَفلتر — silent skip.
- header مرئي لكن cell value = empty.

### 5.4 logo cell
`_NON_EDITABLE_COLS` يَحوي `logo`. الـ cell يُعَرض الـ image (لو موجودة) لكن لا inline edit. Edit عبر RecordForm.

### 5.5 huge value strings
text cells truncated بـ `TEXT_DOTS` (...) لو exceeded width. tooltip يَعرض كامل النص.

### 5.6 days_remaining display
- positive: "X days".
- 0: "Today!".
- negative: "Expired N days ago".
- None: "—".

## 6. المشاكل أو التعقيدات

### 6.1 الحجم: 1,879 سطر
custom rendering + sorting + selection + inline editing + pagination + filtering + tinting = monolithic.

### 6.2 لا QTableView reuse
Qt's built-in table optimizations (virtualization، model/view separation) لا تُسْتَفاد. الـ custom implementation يَحمل overhead.

### 6.3 inline editing race
لو user يُحَرِّر cell، event CASE_UPDATED من thread آخر يَصِل، main_window يُعَيد reload → cell editor قد يُفقد content.
> **mitigation**: editing cell يَفتح modal editor (لا plain inline) — أقل عُرضة.

### 6.4 column width hardcoded heuristics
`_col_pixel_width` يَستخدم rules thumb. لو user يُريد column أوسع، لا UI لـ resize manual.

### 6.5 Status filter UI assumes 5 values
`_STATUS_SORT_ORDER` hardcoded 5. لو user يُضيف status جديد، sort يَكسر (status_name not in dict → default ordering).

## 7. الكسور الحدودية

- يَستورد من `ui.redesign.styles` — UI internal.
- يَستورد `from utils import colors` و `from utils.deadline_status import DeadlineStatus` — utilities.
- لا يَستورد cases_db مباشرة — main_window يُمَرِّر data.
- يُنشئ FilterPopup عند click — UI internal composition.

## 8. الدليل المختصر

- الملف: `ui/redesign/table_widget.py` (1,879 سطر).
- Class: `TableCard(QFrame)` (الرئيسي).
- Internal classes: row widgets، header widgets، pagination bar.
- Constants: `_NON_EDITABLE_COLS`، `_STATUS_SORT_ORDER`، `_MIN/MAX/DEFAULT_FONT_SIZE`، `_CHECKBOX_COL_WIDTH=36`، `_ACTIONS_COL_WIDTH=100`.
- Helpers: `_get_row_status_tint`، `invalidate_row_tint_cache`، `_row_height`، `_header_height`، `_col_pixel_width`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Dynamic column rendering** من column_meta.
- **Per-status row tinting** قابل للتَخصيص.
- **Pagination + sortable** للـ large datasets.
- **Bulk operations toolbar** يَظهر فقط عند selection.
- **Filter popups per column**.
- **Font size scaling**.
- **OCC على inline edits** + revert على conflict.
- **Status sort: Expired top → N/A bottom**.

### 9.2 ما لا يَجب نسخه
- custom widget بـ 1,879 سطر — استخدم QTableView/QAbstractItemModel (أو equivalent reactive table في framework).
- `_col_pixel_width` heuristics hardcoded — يَجب column width preferences في user prefs.
- Status filter assumes 5 values.

### 9.3 الـ open questions
- column resize manual؟
- column visibility toggle مباشرة من header؟
- frozen columns (sticky left)؟
- export selected to clipboard / Excel؟
- multi-sort (sort by 2 columns simultaneously)؟
