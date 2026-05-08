# 19 — Styles (redesign-specific design tokens + QSS)

## 1. الغرض

`ui/redesign/styles.py` (675 سطر) — design tokens + QSS string templates مَخصَّصة للـ redesign UI. parallel مع `ui/theme.py` لكن مع scope مختلف.

## 2. الفكرة الأساسية

`ui/theme.py` كان Section 1+2+3 mixed. `redesign/styles.py` = "Glassmorphism Light" specific tokens + heavy QSS strings للـ redesign components.

## 3. السلوكيات الموجودة

### 3.1 Color tokens (redesign-specific)

- `ACCENT_PRIMARY = '#6352DD'`
- `ACCENT_DARK`, `ACCENT_MUTED`, `ACCENT_HINT`.
- `STATUS_EXPIRED`, `STATUS_DANGER`, `STATUS_WARNING`, `STATUS_SAFE`.
- `OVERLAY_RGBA`, `ROW_SELECTED_RGBA`, `ROW_HOVERED_RGBA`, `ROW_BORDER_RGBA`.

### 3.2 Font

- `FONT_FAMILY = 'Segoe UI'` (أو similar fallback chain).

### 3.3 QSS templates

- `TOPBAR_QSS` — top toolbar.
- `HAMBURGER_BTN_QSS` — sidebar trigger button.
- `GHOST_BTN_QSS`, `GHOST_BTN_SUBTLE_QSS` — ghost buttons.
- `ALERT_BTN_QSS` — alert/warning buttons.
- `PRIMARY_BTN_QSS` — primary actions.
- `STAT_CARD_QSS` — main_window stat cards.
- `SEARCH_INPUT_QSS` — search inputs.
- `TABLE_CARD_QSS`, `TABLE_HEADER_BAR_QSS` — table widget.
- `COMBO_BOX_QSS`, `COLUMN_HEADER_QSS`.
- `PAGINATION_BAR_QSS`, `PAGE_BTN_ACTIVE_QSS`, `PAGE_BTN_INACTIVE_QSS`.
- `ACTION_ICON_BTN_QSS`, `RECORD_COUNT_BADGE_QSS`.
- `SCROLLBAR_QSS` — global custom scrollbar.
- `STATUS_BADGE_MAP`, `status_badge_qss(status)` — per-status badge.
- `CONTEXT_MENU_QSS` — right-click menu.

### 3.4 Constants

- `TEXT_DOTS = '...'` — ellipsis للـ truncation.
- `TEXT_HEADER_SEP` — separator string.

## 4. القواعد والضمانات

### 4.1 Glassmorphism = semi-transparent + blur effect
- backgrounds = `rgba(255,255,255,X)`.
- borders = `rgba(99,82,221,X)` (purple tint).
- cards = soft shadows + rounded corners.

### 4.2 Per-status color mapping
`status_badge_qss(status)` يُولِّد QSS بحسب status. consistency عبر widgets.

### 4.3 Token reuse
QSS templates تَستخدم Python f-strings: `TOPBAR_QSS.format(font=FONT_FAMILY)`. صعب للـ syntax errors بدون testing.

## 5. الحالات الخاصة والـ edge cases

### 5.1 Status not in map
`STATUS_BADGE_MAP.get(status, default)` — graceful fallback إلى gray.

### 5.2 OS font missing
لو 'Segoe UI' غير موجود، Qt يَستخدم system default.

### 5.3 user theme switch
`apply_theme` يَستبدل QSS global. لكن `setStyleSheet(GHOST_BTN_QSS)` على widget مُسَجَّل سابقاً لا يُحَدَّث. inline styles persistent حتى refresh.

## 6. المشاكل أو التعقيدات

### 6.1 ازدواج مع `ui/theme.py`
كلاهما يُعَرِّف tokens. duplication محتمل (ACCENT vs BTN_PRIMARY مثلاً).

### 6.2 QSS strings كبيرة
كل button له ~20 سطر QSS. صعب للـ refactoring.

### 6.3 No central palette swap
لو user يُريد palette جديد، code change. لا runtime swap.

## 7. الكسور الحدودية

- لا imports خارجية (pure constants + strings).
- يُسْتَهلَك من كل redesign UI files.

## 8. الدليل المختصر

- الملف: `ui/redesign/styles.py` (675 سطر).
- Constants: ACCENT_*, STATUS_*, OVERLAY_*, ROW_*.
- QSS templates: TOPBAR_QSS, GHOST_BTN_QSS, PRIMARY_BTN_QSS, إلخ.
- Functions: `status_badge_qss(status)`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Single source of truth للـ tokens**.
- **Per-status badge mapping centralized**.
- **Reusable QSS templates**.
- **Glassmorphism aesthetic** (لو remained).

### 9.2 ما لا يَجب نسخه
- 675 سطر QSS strings — يَنتقل إلى design system حقيقي.
- duplicate مع `ui/theme.py` — توحيد.
- string templates للـ styling — قد يَكون CSS-in-JS أو tailwind في framework آخر.

### 9.3 الـ open questions
- توحيد `ui/theme.py` و `ui/redesign/styles.py`؟
- runtime palette swap (light → dark deep customization)؟
- design tokens external (JSON/YAML) ليتم share مع docs/Figma؟
