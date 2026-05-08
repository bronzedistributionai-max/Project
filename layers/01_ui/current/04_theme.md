# 04 — Theme & Design Tokens

## 1. الغرض

`ui/theme.py` (304 سطر) — ثوابت التصميم الشاملة + theme loading + persistence (per-machine).

## 2. الفكرة الأساسية

ملف واحد يَحوي **3 أقسام مَنفصلة** قابلة للتمييز:
1. **Section 1**: framework-independent values (colors، fonts، dimensions، spacing).
2. **Section 2**: theme loading runtime (read/apply QSS).
3. **Section 3**: PyQt6 QSS helpers للـ inline styling.

## 3. السلوكيات الموجودة

### 3.1 Design Tokens (Section 1)

ثوابت Python بحتة:
- **Colors**: `BG_*`، `BTN_*`، `TEXT_*`، `BORDER_*`، `STATUS_*`.
- **Fonts**: `FONT_TITLE`، `FONT_BODY`، إلخ — tuples `(family, size, weight)`.
- **Spacing**: `PAD_WINDOW`، `PAD_SECTION`، إلخ.
- **Dimensions**: `BTN_HEIGHT=36`، `MIN_TOUCH_TARGET=36` (WCAG).

> الـ palette الحالية = "Glassmorphism Light" (purple-leaning، semi-transparent backgrounds).

### 3.2 Theme Loading (Section 2)

```python
AVAILABLE_THEMES = {'dark': 'style_dark.qss', 'light': 'style_light.qss'}
DEFAULT_THEME = 'light'
```

- `load_theme_qss(theme_name)`: يَقرأ ملف `.qss` من `resources/`.
- `apply_theme(theme_name)`: `app.setStyleSheet(qss)` على الـ QApplication.
- `_get_resources_dir()` يَتعامل مع dev mode + frozen PyInstaller (`sys._MEIPASS`).

### 3.3 Theme Persistence (per-machine)

```python
def get_saved_theme():
    # 1. local_settings.json (per-machine)
    value = local_settings.get('theme')
    if value: return value
    # 2. fallback to settings_db (shared DB)
    value = settings_db.get(UIKeys.THEME)
    if value: return value
    return DEFAULT_THEME
```

- **read priority**: `local_settings.json` → `settings_db` → `DEFAULT_THEME`.
- **write**: `local_settings.json` فقط (`save_theme`).

### 3.4 QSS Helpers (Section 3)

دوال صغيرة تُعيد QSS strings:
- `primary_btn_style()` / `success_btn_style()` / `danger_btn_style()` / `warning_btn_style()` / `secondary_btn_style()`.
- `card_style()`، `entry_style()`، `section_title_style()`.

كلها تَستخدم الـ tokens من Section 1. تَغيير token واحد = تَغيير كل الـ buttons.

## 4. القواعد والضمانات

### 4.1 Per-machine theme = invariant load-bearing (Step 19 / Component E)

> "theme is now a per-machine setting stored in local_settings.json (not the shared DB). This avoids broadcasting one user's dark-mode preference to every other office PC."

سيناريو الكسر: لو theme في shared DB، user يُغَيِّر إلى dark → كل office PCs الأخرى تَستيقظ على dark. هذا **خطأ** UX.

### 4.2 Fallback chain
- `local_settings` فشل → `settings_db` (legacy).
- `settings_db` فشل → `DEFAULT_THEME='light'`.
- لا exception للـ user أبداً.

### 4.3 PyInstaller compatibility
`_get_resources_dir` يُمَيِّز:
- frozen → `sys._MEIPASS / resources`.
- dev → `__file__.parent.parent / resources`.

تَغيير الـ packaging يَحتاج تَحديث هذا.

### 4.4 QSS file fallback
لو `style_dark.qss` لا يُوجَد:
- محاولة default theme.
- لو هذا أيضاً فشل → return ''.
- التطبيق يَعمل بدون styling (degraded UI، لا crash).

## 5. الحالات الخاصة والـ edge cases

### 5.1 تَغيير theme runtime
`apply_theme(theme_name)` يَستخدم `app.setStyleSheet`. الـ widgets الموجودة تُعَيَّد رسمها تلقائياً. لكن inline styles المُسَجَّلة سابقاً عبر `widget.setStyleSheet(...)` لا تَتَأثر — هذه قد تُسْتَخدَم Section 3 helpers، تَحتاج refresh يدوي.

### 5.2 invalid theme_name
`load_theme_qss('mars')`:
- `theme_name not in AVAILABLE_THEMES` → fallback إلى `DEFAULT_THEME`.

### 5.3 settings_db في client mode
`get_saved_theme` يُحاول قراءة من `settings_db`. في client mode، هذا يَمر بـ `_RemoteModule` proxy → RPC. لو الـ server unreachable، الـ `try/except` يَفشل بصمت → fallback إلى DEFAULT.

## 6. المشاكل أو التعقيدات

### 6.1 خلط 3 مسؤوليات في ملف واحد
- design tokens.
- theme loading.
- inline QSS helpers.
> "Section 1 — Framework-Independent" تَعليق يَدلّ على أن الـ tokens يَجب أن تَكون منفصلة. حالياً مع الـ helpers في نفس الملف.

### 6.2 ازدواج design tokens مع `ui/redesign/styles.py`
الـ redesign له `styles.py` (675 سطر) يُعَرِّف tokens خاصة بـ redesign UI. هل هي نفس tokens؟ مَختلفة؟ — يُغَطَّى في تقرير 19.

### 6.3 inline styles vs global QSS
بعض القيم في Section 3 تُكَرِّر ما هو موجود في `style_dark.qss`. مَصدر الحقيقة غير واضح.

## 7. الكسور الحدودية

- يَستورد `from utils import local_settings` و `from modules import settings_db` — UI ↔ Repository (ضرورة لـ persistence).
- يَستورد `from utils.setting_keys import UIKeys` — constants.
- لا اعتماد على cases_db أو domain — clean.

## 8. الدليل المختصر

- الملف: `ui/theme.py` (304 سطر).
- الـ tokens: `BG_*`, `BTN_*`, `TEXT_*`, `BORDER_*`, `STATUS_*`, `FONT_*`, `PAD_*`, `BTN_HEIGHT`, إلخ.
- Functions: `load_theme_qss`، `apply_theme`، `get_current_theme`، `get_saved_theme`، `save_theme`.
- Helpers: `primary_btn_style`، `card_style`، `entry_style`، `section_title_style`، إلخ.
- Markers: Step 19 / Component E.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Per-machine theme persistence** (لا تَنشره عبر shared DB).
- **Fallback chain للـ persistence read**.
- **PyInstaller-compatible resource resolution**.
- **Single source of truth للـ tokens** — تَغيير token واحد يُحَدِّث كل widgets.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- QSS strings (Qt-specific).
- `setStyleSheet(...)` runtime injection — قد يَكون CSS variables / theming API في framework آخر.
- 3 أقسام في ملف واحد — يَستحق فصل.

### 9.3 الـ open questions
- هل design tokens يَجب أن تَكون في طبقة منفصلة (Shared Foundation) لا في UI؟
- هل `ui/theme.py` و `ui/redesign/styles.py` يَجب أن يَتَوحَّدا؟
- هل theme persistence يَنتمي إلى Configuration & Identity أم UI؟
