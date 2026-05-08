# 09 — Excel Exporter (`excel_exporter.py`)

## 1. الغرض

`modules/excel_exporter.py` (443 سطر) = export all cases من DB إلى Excel (.xlsx) مع human-readable headers + computed fields. round-trip compatible مع `excel_importer`.

## 2. الفكرة الأساسية

- Single entry: `export_cases(path, cases=None, scope=None) → int`.
- Atomic write: tmp + os.replace.
- Formula-injection defense.
- Column ordering respects column_meta_db display_order.

## 3. السلوكيات الفعلية

### 3.1 Public surface
- `export_cases(path, cases=None, scope=None)` → `int` (count).

### 3.2 Atomic write (lines 151-189)

```python
tmp_path = path.with_suffix('.xlsx.tmp')
_write_excel_workbook(tmp_path, ...)
_replace_export_file(tmp_path, path)  # atomic os.replace + retry
```

retry على PermissionError: 0.1s، 0.2s، 0.4s (sharing violation distinguished من write permission denied).

### 3.3 Formula-injection defense (lines 38-94)

#### Batch 08 / Snake.md 7.24 invisible-prefix normalization
maps invisible Unicode prefixes (BOM، zero-width، directional formatting) to None قبل formula check:

```python
INVISIBLE_PREFIX_CHARS = {
    '﻿',  # BOM
    '​', '‌', '‍',  # zero-width
    '‪', '‫', '‬', '‭', '‮',  # directional
    ...
}
```

#### F-014 leading whitespace strip (line 94)
strip leading whitespace قبل formula-prefix check — Excel ignores leading whitespace.

#### ASC-01 widen invisible-prefix stripset (lines 54-74)
catch every control-adjacent hider Excel still evaluates.

#### Formula prefix check
لو cell value starts with `=`, `+`, `-`, `@` بعد strip → prefix with `'` (single quote escape).

### 3.4 Column ordering (F-015 + EXP-01)

```python
# F-015: build columns from column_meta_db (NOT hardcoded)
meta = column_meta_db.get_all(scope)

# EXP-01: sort by display_order/sort_order
sorted_cols = sorted(meta, key=lambda c: (c.display_order, c.id))

# Computed columns appended at end
final = sorted_cols + [
    'id', 'days_remaining', 'deadline_status', 'status_name', 'exp_date_is_na'
]
```

Pre-fix EXP-01: legacy hardcoded list — user-customized column order ignored.

### 3.5 CLI-11 vectorized column widths (lines 128-143)

```python
# Old: O(N*M) double loop
# New: O(N+M) via pandas .apply()
widths = df.applymap(lambda v: len(str(v))).max()
```

clamped [10, 50] chars (line 143).

### 3.6 Edge cases

- Empty case list → raises `UserVisibleValueError`.
- Column metadata unavailable → fallback to hardcoded layout (lines 344-365).
- Permission errors during write → distinguish "file open elsewhere" (sharing) vs "no write permission" (lines 151-189).
- Width calculation failure → log + continue (cosmetic، line 146-148).

### 3.7 Round-trip compatibility
column headers match `excel_importer` expectations.

## 4. القواعد والضمانات

### 4.1 Atomicity
**الضمان**: existing file preserved لو write fails.

### 4.2 Formula-injection defense
**الضمان**: malicious cell values لا تُنَفَّذ في Excel على re-open.

### 4.3 F-015 column meta source
**الضمان**: respects user-customized column names per workspace.

### 4.4 EXP-01 display_order
**الضمان**: respects user-customized column ordering.

### 4.5 CLI-11 vectorized widths
**الضمان**: large exports لا تَنزَل في O(N*M).

### 4.6 ASC-01 + F-014 + Batch 08 / Snake.md 7.24
**الضمان**: invisible-prefix attacks blocked.

### 4.7 Round-trip safe
**الضمان**: export → re-import works.

## 5. الـ Edge cases المُعالَجة

- Empty case list → UserVisibleValueError.
- Column meta unavailable → fallback hardcoded.
- Sharing violation (file open elsewhere) → distinguished + retry.
- No write permission → distinguished + immediate fail.
- Width calc failure → cosmetic، log + continue.
- Invisible-prefix Unicode → mapped to None قبل formula check.
- Leading whitespace + formula → strip then check (F-014).
- Large export → vectorized widths.
- pre-v17 rows lacking display_order → defensive fallback.

## 6. التَعقيدات

- 443 سطر.
- KNOWN LIMITATION (lines 283-288): assumes cases_db + column_meta_db proxy installed قبل export. delayed async proxy install would break client-mode export.
- Retry only during final os.replace. initial tmp write not retried (lines 159-171).

## 7. كسور الحدود

### 7.1 excel_exporter → cases_db، column_meta_db (Repository)
- lazy imports (lines 290، 302).
- acceptable read-only consumption.

### 7.2 No DB writes
- pure read + format + write file.

## 8. الدليل المختصر

**File**: `modules/excel_exporter.py` (443 سطر).
**Public**: export_cases.
**Helpers**: _sanitize_cell، _write_excel_workbook، _replace_export_file.
**Markers**: F-014، F-015، ASC-01، CLI-11، EXP-01، Batch 08 / Snake.md 7.24.
**Constants**: column widths [10, 50] chars.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Atomic write (tmp + replace).
- Formula-injection defense (invisible prefix + leading ws + strip + escape).
- Column meta source (F-015 + EXP-01).
- CLI-11 vectorized widths.
- Round-trip compatibility.

### 9.2 ما لا يَنتقل بشكله الحالي
- pandas + openpyxl coupling.
- Hardcoded column width clamp.
- Lazy proxy import (KNOWN LIMITATION).

### 9.3 ما هو غير مَحسوم
- شَكل الـ Excel writer (pandas vs openpyxl direct vs streaming).
- شَكل الـ formula-injection defense (escape vs reject).
- هل streaming export لـ very large datasets؟
