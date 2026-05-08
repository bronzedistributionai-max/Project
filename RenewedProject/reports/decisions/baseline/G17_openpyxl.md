# G17 — openpyxl

## القَرار

**openpyxl 3.1.5+**

```toml
openpyxl = ">=3.1.5,<4.0"
```

Use cases: Excel import (parser_service) + Excel export (excel_formatter).

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **openpyxl 3.1.5** (Q2 2024) دَعَم Python 3.13.
- 3.x stable line.
- pin `<4.0` للحماية.

## الميزات المطلوبة

| الميزة | المرجع |
|---------|---------|
| `load_workbook(filename, data_only=True/False)` | Services parser_service |
| `Workbook()` constructor | Services excel_formatter |
| `ws.iter_rows()` للـ memory-efficient parsing | Services parser_service |
| `ws.cell(row, column).value` | Services parser_service |
| Excel epoch base **1899-12-30** (NOT 1900-01-01) | Services Blueprint §10 line 880 |
| Number format detection | للـ date inference |
| Formula scrubbing (F-37) | Services Architecture line 91 |
| xlsx-bomb defense (CLI-10) — row count probe BEFORE load | Services Architecture line 91 |
| `read_only=True` mode للـ memory efficiency | بَناء على blueprint §parser |

## Use Cases

- Excel import (cases data ingestion).
- Excel export (case lists، reports).
- Logo/attachment extraction (إن لَزِمَ).

## ما هو ممنوع

- ❌ Excel epoch base 1900-01-01 (regression — must use **1899-12-30** per Batch 6.5).
- ❌ Loading workbook بدون xlsx-bomb defense (memory exhaustion risk).
- ❌ Allowing formulas في user-provided imports (F-37 formula scrubbing).
- ❌ `xlrd` (legacy، .xls only).
- ❌ `xlwt` (legacy write).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.
