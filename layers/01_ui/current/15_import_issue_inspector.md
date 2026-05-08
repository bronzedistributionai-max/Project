# 15 — Import Issue Inspector

## 1. الغرض

`ui/redesign/import_issue_inspector.py` (1,403 سطر) — dialog لإصلاح fixable items من ImportReport (date parse failures + similar).

## 2. الفكرة الأساسية

import_validator يُنتج `WarningItem` per failed-to-parse value. instead of rejecting الـ row، نَعرض للـ user واجهة لـ تصحيح يدوي. user يَكتب القيمة الصحيحة، الـ row يُمَرَّر مرة أخرى عبر validate.

## 3. السلوكيات الموجودة

### 3.1 WarningItem display

list view مع per-item:
- row number (display_row_num).
- field_name (e.g. exp_date).
- original_value (as appeared في Excel).
- reason (e.g. "Could not parse '14/Jan/2025'").
- correction input (QLineEdit).
- case_trademark (للـ identification).

### 3.2 Bulk apply

"Apply same correction to similar values":
- detect similar pattern (e.g. كل dates بـ format "DD/MMM/YYYY").
- propose bulk fix.
- user confirms.

### 3.3 Skip Fixable

"Skip All Fixable Items" button — يَتَجاوز الإصلاح، rows فيها fixable issues تُسَجَّل كـ invalid.

### 3.4 Row Delete

per-row "Delete" button → الـ row يُحذَف من الـ import (لا يُعالَج).

### 3.5 Bulk Delete

"Delete All Selected" → كل الـ rows المُختارة تُلْفَظ.

### 3.6 Apply Corrections

عند Save:
- collect corrections dict.
- `import_validator.apply_corrections(rows, corrections)` → updated ImportReport.
- return إلى ImportWindow stage.

### 3.7 F-038 — `WarningItem` from `utils.rpc_types`

```python
from utils.rpc_types import ImportReport, WarningItem
```

ليس من `import_validator`. السبب: في client mode، `import_validator` يَكون proxied → `WarningItem` يَكون proxy callable، not real dataclass → `isinstance(WarningItem)` يَفشل.

`utils.rpc_types` يَحمل dataclasses الـ "shape-only" بدون proxies.

### 3.8 Search + filter

- search input للـ row identifier.
- filter by field_name (e.g. only show exp_date issues).
- filter by reason category.

### 3.9 Per-row preview

click على row → show original Excel row data (read-only context).

## 4. القواعد والضمانات

### 4.1 4 features verified
المستخدم سابقاً تَحقَّق من 4 ميزات:
1. **Row Delete**: per-row delete works.
2. **Bulk Delete**: select multiple → delete works.
3. **Skip Fixable**: skip all → rows flagged invalid.
4. **Bulk Apply**: pattern detection + apply works.

### 4.2 Corrections لا تُغَيِّر original Excel file
كل التَصحيحات in-memory في `rows: list[dict]`. الـ Excel على disk لا تُعَدَّل.

### 4.3 apply_corrections يُعَيِّد بناء ImportReport كاملاً
لا "patch" — يَستدعي validate من جديد على corrected rows. يَلتقط أي issues جديدة من تَصحيحات سيئة.

### 4.4 F-038 invariant: dataclasses imported from rpc_types
لو caller يَستورد `WarningItem` من `import_validator`:
- standalone mode: works (real class).
- client mode: fails (proxy callable, not class).

### 4.5 case_trademark display for orientation
user يَعرف "أي case" يُحَرِّر بسرعة من الـ trademark name، حتى لو row_index لا يَكفي.

## 5. الحالات الخاصة والـ edge cases

### 5.1 large number of warnings (1000+)
list virtualization يَعمل. لكن bulk apply على 1000+ قد يَكون بطيء.

### 5.2 correction is also invalid
user يُصَحِّح "14/Jan/2025" إلى "Jan/14/2025" (still wrong). على Apply، validate يُعَيِّد raise → re-display.

### 5.3 user يَحذف essential field value
لو user يَحذف trademark_name من row → row يَصير invalid على re-validate.

### 5.4 dialog مغلق دون apply
all corrections تُفقد. لا confirm "are you sure?".

### 5.5 mixed scope import
لو import يَحوي rows لـ scopes مختلفة (شذوذ)، الـ inspector يَستخدم scope واحد للـ validation.

## 6. المشاكل أو التعقيدات

### 6.1 الحجم: 1,403 سطر
list view + per-row controls + bulk operations + filtering + preview = كثير.

### 6.2 لا "undo correction"
user يُصَحِّح، يَعود للـ previous state غير ممكن إلا بـ re-typing.

### 6.3 pattern detection heuristic
"similar values" detection يَستخدم regex. لو pattern غير شائع، detection يَفشل.

### 6.4 لا keyboard shortcuts
بدون mouse heavy. user يَدخل 100 corrections عبر mouse فقط.

## 7. الكسور الحدودية

- `from utils.rpc_types import ImportReport, WarningItem` — F-038.
- `from ui.base_window import BaseWindow` — clean.
- `from utils.date_utils import to_date` — utility.
- `from utils.exceptions import ImportValidationError` — exception type.
- يَستهلك `import_validator.apply_corrections` — service.

## 8. الدليل المختصر

- الملف: `ui/redesign/import_issue_inspector.py` (1,403 سطر).
- Class: `ImportIssueInspector(BaseWindow)`.
- Methods: `_load_warnings`، `_on_correction`، `_on_bulk_apply`، `_on_skip_all`، `_on_row_delete`، `_on_bulk_delete`، `_on_apply`.
- Markers: F-038 (rpc_types imports).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **In-memory corrections** — Excel غير مُعَدَّل.
- **Re-validate after corrections** — لا silent acceptance.
- **Bulk apply** with pattern detection.
- **Skip All Fixable** option.
- **Row delete** (single + bulk).
- **Cross-mode dataclass imports** (rpc_types pattern لـ client mode safety).

### 9.2 ما لا يَجب نسخه
- 1,403 سطر — split إلى components.
- mouse-heavy UI — يَستحق keyboard shortcuts.
- regex pattern detection hardcoded.

### 9.3 الـ open questions
- undo per-correction؟
- preview Excel row context (نص أصلي)؟
- ML-based pattern detection للـ "similar values"؟
- correction history (re-use across imports)؟
