# 18 — Filter Popup

## 1. الغرض

`ui/redesign/filter_popup.py` (392 سطر) — popup للـ per-column filtering. يَفتح من filter icon في table header.

## 2. الفكرة الأساسية

Excel-like column filter. user يَضغط على funnel icon في column header → popup يَظهر مع distinct values + checkboxes. user يَختار، يَضغط Apply → table reloads مع الـ filter.

## 3. السلوكيات الموجودة

### 3.1 Distinct values per column

`cases_db.get_distinct_column_values(column_name, scope=, other_filters=)`:
- يَرجع sorted distinct values.
- "(Blank)" bucket لـ NULL/empty.
- cascading: لو filters أخرى موجودة، distinct يَحترمها.

### 3.2 Search input within popup

لو column له 1000 distinct values، user يَكتب in search → list يَتَفَلتر.

### 3.3 Select All / Clear All

quick toggles.

### 3.4 Date column = range picker

لو column type=date:
- "From" + "To" date pickers.
- "Include blank" checkbox.

### 3.5 Apply button

- collect selected values → `column_values` dict في filter.
- publish to main_window → reload_table.

### 3.6 Clear filter

- "Clear Filter" button → remove this column from filters.

### 3.7 Sticky popup positioning

- يَظهر تحت header cell.
- close on outside click.
- on parent resize → reposition or close.

## 4. القواعد والضمانات

### 4.1 Cascading distinct values
لو user already filtered country=US، distinct values for "city" تَعرض فقط cities تَعمل with US. يَمنع "select X then nothing matches" UX.

### 4.2 (Blank) explicit
NULL + empty string treated identically في filter logic. user يَرى bucket واحد.

### 4.3 Date range optional bounds
"From" أو "To" أو الاثنان. open bound = NULL.

### 4.4 Filter persistence within session
لو user يُغلق popup ثم يُعَيد فتحه، الـ selection يَبقى (per session).

### 4.5 Cross-scope refused (F-018 from cases_db)
لو scope='*'، column_values filter rejected → DatabaseError. UI لا يُتيح cross-scope filtering لـ هذا السبب.

## 5. الحالات الخاصة والـ edge cases

### 5.1 column with > 10K distinct values
search debounced. لكن initial query على 10K values قد يَكون بطيء على large DBs.

### 5.2 column with 1 value
popup يَعرض value واحد + (Blank) لو applicable. توضيحياً.

### 5.3 column dropped أثناء popup مفتوحة
distinct query يَفشل → popup يُغلق + error.

### 5.4 date range invalid
"From" > "To" → no results. لا UI warning صريح.

## 6. المشاكل أو التعقيدات

### 6.1 distinct values query قد يَكون بطيء
على large DBs بدون index، scan كامل. main_window يُمَرِّر `other_filters` ليُقَلِّص النطاق.

### 6.2 لا multi-column filter في popup واحد
كل column له popup منفصل. لا Excel-like AutoFilter متَكامل.

### 6.3 popup positioning fragile
على resize/scroll، popup قد يَطفو خارج الـ viewport.

## 7. الكسور الحدودية

- `from ui.redesign.styles import (...)` — UI internal.
- يَستهلك `cases_db.get_distinct_column_values` — UI ↔ Repository (consistent مع باقي main_window).
- يُمَرِّر filter dict عبر signal/event للـ main_window.

## 8. الدليل المختصر

- الملف: `ui/redesign/filter_popup.py` (392 سطر).
- Class: `FilterPopup(QFrame)` (typically).
- Methods: `_load_distinct`، `_on_search`، `_on_select_all`، `_on_apply`، `_on_clear`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Cascading distinct values** (filter X يَتَأَثَّر بـ filters أخرى).
- **(Blank) bucket explicit**.
- **Search within popup للـ large lists**.
- **Date range with optional bounds**.
- **Cross-scope refused** (consistent مع DB layer).
- **Filter persistence within session**.

### 9.2 ما لا يَجب نسخه
- popup positioning manual — قد يَكون CSS positioning أقوى.
- per-column popup منفصل — قد يَكون unified filter pane.

### 9.3 الـ open questions
- saved filter sets (favorites)؟
- filter chips بدلاً من popup-on-demand؟
- regex/contains/starts-with operators بدلاً من exact match؟
