# 06 — Excel Importer (`excel_importer.py`)

## 1. الغرض

`modules/excel_importer.py` (730 سطر) = **Stage 1** من import pipeline. read-only Excel reader + value cleaner.

## 2. الفكرة الأساسية

- read Excel file، convert rows إلى `list[dict]`.
- ZERO processing، ZERO validation، ZERO DB I/O.
- ZERO project imports — pandas + openpyxl only.

## 3. السلوكيات الفعلية

### 3.1 Public surface
- `get_sheet_names(path, max_mb)` → `list[str]`.
- `get_headers(path, sheet_name=0, max_mb=None)` → `list[str]`.
- `read_file(path, column_mapping=None, sheet_name=0, max_mb=None, formula_cells_out=None)` → `list[dict]`.

### 3.2 Two read modes
- **With column_mapping** (legacy): extract only mapped columns، rename via mapping.
- **Without column_mapping** (None): read all columns، use cleaned header names.

### 3.3 Value cleaning (`_clean_value`)
- NaN → None.
- pd.Timestamp / datetime → ISO string.
- whole float → int.
- formula strings (`="=...`) → None (F-37).
- numpy scalars (int64، float64، bool_) → `.item()` для Python primitives (RPC serialization).
- pandas NA / NaT → treated same as NaN.

### 3.4 CLI-10 lightweight row-count probe (lines 40-74، 631-662)

```python
# BEFORE pd.read_excel:
ws = openpyxl.load_workbook(path, read_only=True, data_only=True).active
estimated_rows = ws.max_row
estimated_cells = estimated_rows * num_cols * _BYTES_PER_CELL_ESTIMATE
if estimated_cells > _IMPORT_PEAK_MEMORY_MB_BUDGET * 1024 * 1024:
    raise ValueError("file would exceed memory budget")
```

xlsx-bomb defense (compressed file expanding 20:1 in memory).

### 3.5 F-09 / CLI-09 file handle pattern (lines 664-667)

```python
with open(path, 'rb') as fh:
    df = pd.read_excel(fh, ...)
```

releases OS handle على exception. prevents "file locked" على Windows post-import.

### 3.6 F-37 formula scrubbing (lines 195-259)

```python
if isinstance(value, str) and value.startswith('='):
    if formula_cells_out is not None:
        formula_cells_out.append({
            'row_index': i,
            'column': col_name,
            'sample': value[:80],  # IMP-01: log truncated
        })
    return None
```

unevaluated formula strings → None + log + optional surface to UI.

### 3.7 F-37b (deferred)

**KNOWN LIMITATION** (lines 195-222): cached formula values (numeric) accepted silently.
- formula `="=TODAY()"` saved as cached value `2026-04-26` accepted as legitimate data.
- fix requires dual-mode openpyxl open + UI documentation.
- deferred to separate PR. documented في PLANS_v2.md / AUDIT_FIXES_LOG.md.

### 3.8 _detect_header_row (lines 302-346)

scan_rows=10 default. returns row with most non-empty text cells. handles merged title rows (e.g. "SPAIN") above headers.

### 3.9 dropna(how='all') filtering (line 709)

removes all-null rows. each result row must have ≥ 1 non-null value.

### 3.10 Configuration thresholds

- `_IMPORT_PEAK_MEMORY_MB_BUDGET = 500 MB`.
- `_BYTES_PER_CELL_ESTIMATE = 1024 bytes` (1 KB/cell).
- `IMPORT_MAX_ROWS = 200,000` (default، from settings_db).
- `scan_rows = 10` (default).

## 4. القواعد والضمانات

### 4.1 Zero project imports
**الضمان**: standalone library. no coupling. role model للـ utility modules.

### 4.2 CLI-10 xlsx-bomb defense
**الضمان**: malicious / pathological files rejected قبل OOM.

### 4.3 F-09 file handle release
**الضمان**: Windows file lock cleared على exception.

### 4.4 F-37 formula scrubbing
**الضمان**: unevaluated formulas لا تَدخل DB.
**Tripwire (F-37b)**: cached formula values still accepted — KNOWN LIMITATION.

### 4.5 _clean_value Python primitives
**الضمان**: numpy scalars converted لـ RPC serialization.

### 4.6 numeric primitives + ISO dates
**الضمان**: round-trip via JSON safe.

## 5. الـ Edge cases المُعالَجة

- File not found → FileNotFoundError.
- .xls (legacy) → ValueError (upgrade message).
- File too large على disk → ValueError.
- File would exceed memory budget → ValueError (CLI-10).
- Sparse sheet (high max_row) → over-count accepted.
- Compressed xlsx-bomb → reject.
- MemoryError on load → caught، re-raised as ValueError.
- Duplicate target fields في mapping → ValueError.
- No matching columns → ValueError.
- Formula cells → scrubbed (F-37).
- Merged title rows → _detect_header_row.
- numpy scalars → .item().
- pandas NA / NaT → None.

## 6. التَعقيدات

- 730 سطر.
- Multiple read paths (sheets، headers، data).
- Memory budget calc heuristic (1 KB/cell estimate).
- F-37b deferred = known accepted risk.

## 7. كسور الحدود

### 7.1 ZERO project imports
- pandas + openpyxl only.
- **Role model**.

### 7.2 IMPORT_MAX_ROWS read from settings_db
- Indirect coupling via threshold value (passed by caller).

## 8. الدليل المختصر

**File**: `modules/excel_importer.py` (730 سطر).
**Public**: get_sheet_names، get_headers، read_file.
**Markers**: F-09، F-37، F-37b (deferred)، CLI-09، CLI-10، IMP-01، Batch 08 / Snake.md 7.10.
**Constants**: _IMPORT_PEAK_MEMORY_MB_BUDGET=500 MB، _BYTES_PER_CELL_ESTIMATE=1024، IMPORT_MAX_ROWS=200000.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Stage 1 read-only model.
- Memory budget gate قبل load.
- Formula scrubbing.
- File handle release pattern.
- Header detection heuristic.
- Numpy → Python primitive conversion.

### 9.2 ما لا يَنتقل بشكله الحالي
- pandas + openpyxl coupling.
- F-37b cached formulas (deferred).
- Heuristic memory estimate.

### 9.3 ما هو غير مَحسوم
- شَكل الـ Excel reader (pandas vs openpyxl direct vs streaming).
- F-37b dual-mode (data_only=True comparison).
- Cross-platform support.
