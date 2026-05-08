# 08 — History Window

## 1. الغرض

`ui/history_window.py` (364 سطر) — read-only viewer لـ `history_log` (audit trail).

## 2. الفكرة الأساسية

3 modes للـ window:
- **`mode='all'`** — Full History (lobby).
- **`mode='today'`** — Today's Edits.
- **`mode='case'`** — Case History (لـ case واحد).

read-only → `pause_notifications=False` (notifications تُكمَل أثناء browsing).

## 3. السلوكيات الموجودة

### 3.1 Filter + Search

- `_filter_combo`: All / Insert / Update / Delete / Import.
- `_search_input`: substring search على values.
- debounce timer (300ms typical) قبل re-query.

### 3.2 Type styling

```python
_TYPE_COLORS = {
    'INSERT': STATUS_SUCCESS,
    'UPDATE': STATUS_INFO,
    'DELETE': STATUS_ERROR,
    'IMPORT': STATUS_WARNING,
}
_TYPE_EN = {'INSERT': 'Insert', ...}
```

كل entry تُلَوَّن بحسب نوع العملية.

### 3.3 Auto-refresh on data changes

`events_to_subscribe`:
- `CASE_UPDATED`
- `CASE_ADDED`
- `CASE_DELETED`
- `IMPORT_COMPLETED`

كل event يَستدعي `_on_data_changed` → re-query + re-render.

### 3.4 Configurable max display

`SystemKeys.HISTORY_MAX_DISPLAY` (default 500). يَمنع loading آلاف الـ records في memory.

### 3.5 case-mode عرض

لو `mode='case'`، title = "Case History: <name>"، يَستدعي `history_db.get_by_case(case_id)`. يَستخدم `idx_history_case_date` (composite index من v14b) للأداء.

## 4. القواعد والضمانات

### 4.1 read-only يَعني pause=False
لا تُؤَثّر على notifications. user يُمكنه browsing بدون silence أثناء تركيزه على نافذة أخرى.

### 4.2 max display cap
لا load كل history (قد يَكون 100k+). cap at HISTORY_MAX_DISPLAY.

### 4.3 debounce على search
typing سريع لا يُحَفِّز query لكل keystroke.

### 4.4 type filter strict
"Insert" يَعني فقط INSERT entries. لا fallback إلى UPDATE.

### 4.5 auto-refresh on writes
لا "stale data" — كل write event في النظام يُحَفِّز refresh.

## 5. الحالات الخاصة والـ edge cases

### 5.1 case_id soft-deleted
الـ case قد يَكون soft-deleted، لكن history_log يَبقى. `case_id_snapshot` (v21-A) يَضمن أن audit يَنجو حتى من hard delete.

### 5.2 search empty
لا filter — يَعرض كل records تحت type filter.

### 5.3 case_name None
default = '' في title. لا crash.

### 5.4 settings_db.get(HISTORY_MAX_DISPLAY) فشل
fallback إلى `_DEFAULT_MAX_ALL_RECORDS=500`.

## 6. المشاكل أو التعقيدات

### 6.1 لا pagination
500 records max. لو user يَريد records أقدم، لا UI لـ "load more".

### 6.2 No export
history لا يُمكن تصديره من هذا الـ window. user يَستخدم `excel_exporter` على cases (مع history مَدْمَجة).

### 6.3 IP address column
v19 أَضاف `history_log.ip_address`. الـ window قد لا يَعرضها (gap محتمل — يَحتاج تحقق).

## 7. الكسور الحدودية

- يَستورد `from modules import history_db, settings_db` — UI ↔ Repository.
- يَستورد `from ui.base_window import BaseWindow` — UI internal.
- لا يَكتب على DB — read-only.

## 8. الدليل المختصر

- الملف: `ui/history_window.py` (364 سطر).
- Class: `HistoryWindow(BaseWindow)`.
- Modes: 'all'، 'today'، 'case'.
- Constants: `_TYPE_EN`، `_TYPE_COLORS`، `_FILTER_MAP`، `_DEFAULT_MAX_ALL_RECORDS=500`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **read-only ⇒ no notification pause**.
- **auto-refresh on data events**.
- **Display cap** لـ memory bound.
- **Debounced search**.
- **Per-case mode** يَعرض trail واحد فقط.

### 9.2 ما لا يَجب نسخه
- 3 modes في class واحد — قد يَكون 3 components مَنفصلة.
- inline color mapping — يَنتقل إلى design system.

### 9.3 الـ open questions
- pagination أم infinite scroll؟
- Export to CSV/Excel؟
- IP filter؟ user filter؟
- diff view بين old/new value؟
