# 17 — Sidebar Drawer

## 1. الغرض

`ui/redesign/sidebar.py` (403 سطر) — overlay drawer يَنزلق من اليسار. يَحوي navigation + secondary actions.

## 2. الفكرة الأساسية

mobile-style sidebar drawer. hamburger button في main_window → click → sidebar slides in. semi-transparent overlay على الـ main UI. click خارج → slides out.

## 3. السلوكيات الموجودة

### 3.1 Slide animation

`QPropertyAnimation`:
- open: x من -width إلى 0.
- close: x من 0 إلى -width.
- duration ~250ms، easing curve.

### 3.2 Overlay backdrop

semi-transparent overlay على main UI:
- `QGraphicsOpacityEffect` أو `setStyleSheet(rgba(...))`.
- click → close drawer.

### 3.3 Items

- Workspace switcher: Trademarks / Legal Cases (radio buttons).
- "Manage Statuses" → StatusManager.
- "Manage Columns" → opens settings to columns tab.
- "Theme: Dark / Light" toggle.
- "About" → version info.
- "Quit" → confirm + quit.

### 3.4 Workspace switcher

- radio buttons → `app_state.set_active_scope(scope)` → publish `SCOPE_CHANGED`.
- main_window يَستجيب → reload.

### 3.5 Theme toggle

- check current → flip → `theme.apply_theme(new)` + `theme.save_theme(new)`.

### 3.6 Keyboard shortcut

- `Ctrl+B` typically للـ toggle (لو implemented).

## 4. القواعد والضمانات

### 4.1 Animation cancellable
لو user يُغلق mid-open، animation يَتوقف ويَعكس.

### 4.2 Backdrop dismiss
click خارج drawer → close. UX متَوَقَّع.

### 4.3 Workspace switch immediate
لا confirmation. user يَنتقل فوراً → main_window يَتجاوب.

### 4.4 Theme switch immediate
لا restart needed. live reload.

## 5. الحالات الخاصة والـ edge cases

### 5.1 main_window resized أثناء drawer مفتوحة
animation أو layout قد يَنكسر. تُعالَج عبر eventFilter على parent.

### 5.2 quit من drawer
يُحَفِّز نفس flow كـ tray quit. confirmation لو import active.

### 5.3 theme flip أثناء settings_window مفتوحة
كل windows تُعَيد رسمها. لكن inline styles (من theme.X_style) لا تُعَيَّد تلقائياً — تُحتاج refresh signal.

## 6. المشاكل أو التعقيدات

### 6.1 sidebar items hardcoded
كل item في class. لو user يُريد custom shortcut، code change.

### 6.2 لا badges
"Manage Statuses" لا يَعرض count. user يَفتح ليَعرف.

## 7. الكسور الحدودية

- `from ui.redesign.styles import (...)` — UI internal.
- لا يَستورد cases_db أو services — clean.
- يُحَفِّز events عبر event_bus بدلاً من direct calls.

## 8. الدليل المختصر

- الملف: `ui/redesign/sidebar.py` (403 سطر).
- Class: `SidebarDrawer(QWidget)`.
- Methods: `open`، `close`، `toggle`، `_on_workspace_change`، `_on_theme_change`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Slide-in drawer pattern** للـ navigation.
- **Backdrop dismiss**.
- **Workspace switcher** prominent.
- **Theme toggle live**.

### 9.2 ما لا يَجب نسخه
- hardcoded items — قد يَكون configurable.
- inline `QPropertyAnimation` — قد يَكون declarative في framework آخر.

### 9.3 الـ open questions
- pinnable sidebar (always visible)؟
- nested menus (settings tree)؟
- search items داخل sidebar؟
