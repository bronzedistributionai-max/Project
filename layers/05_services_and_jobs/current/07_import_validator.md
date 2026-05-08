# 07 — Import Validator (`import_validator.py`)

## 1. الغرض

`modules/import_validator.py` (853 سطر) = **Stage 2** من import pipeline. validate + classify + dedup + scope-aware. لا DB writes، لا UI، لا events.

## 2. الفكرة الأساسية

receives `list[dict]` من `excel_importer.read_file()` → produces `ImportReport` للـ writer.

3-stage pipeline:
1. fetch reference data (statuses، column meta، existing case keys).
2. process each row (classify، parse dates، dedup).
3. aggregate results (new، duplicate، invalid، warnings، fixable).

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
@dataclass
class WarningItem:
    row_index: int
    field_name: str
    original_value: str
    reason: str
    display_row_num: int
    case_trademark: str  # for fixable date parse failures

@dataclass
class ImportReport:
    new: list[dict]
    duplicate: list[dict]
    invalid: list[dict]
    new_statuses: list[str]
    warnings: list[str]
    fixable_items: list[WarningItem]
    # F-017:
    essential_mapping_snapshot: dict  # {role: column_name} frozen
    cache_generation_at_capture: int  # for freshness check

def validate(rows, extra_date_fields, scope) → ImportReport
def apply_corrections(rows, corrections, extra_date_fields, scope) → (modified_rows, ImportReport)
```

### 3.2 F-017 atomic snapshot (lines 501-535)

```python
# Capture (mapping, generation) under ONE lock to prevent
# concurrent invalidation landing between reads
with column_meta_db._cache_lock:
    mapping = column_meta_db.get_essential_mapping(scope)
    generation = column_meta_db.get_cache_generation(scope)

# Stored in ImportReport for writer to verify
report.essential_mapping_snapshot = mapping
report.cache_generation_at_capture = generation
```

Pre-fix: race window between mapping read + generation read → writer used stale data.

### 3.3 F-005 scope-aware duplicate detection (lines 126-127، 496-499، 1025-1028)

duplicate keys + metadata read from TARGET workspace، not active workspace:
```python
existing_keys = cases_db.get_all_keys(scope=scope)  # target workspace
```

### 3.4 F-21 _row_num pre-stamp (lines 142-146، 407-411)

```python
for i, row in enumerate(rows):
    row['_row_num'] = i + 2  # +1 for header, +1 for 1-indexed
```

preserves original Excel row numbers across re-validations on filtered subsets (e.g. `apply_corrections`).

### 3.5 F-30 origin namespace (lines 286-294، 613-623، 731-735)

```python
# 'existing' = DB row's case_id
# 'incoming' = row's _row_num within import file
key = (origin, identifier, ...)  # tagged tuple
```

prevents collision: existing case_id=42 vs incoming row_num=42.

### 3.6 Duplicate key formula (lines 320-323)

```python
def _make_key(trademark, app_no, country):
    return (
        normalize(trademark),  # trim + lower
        normalize(app_no),
        normalize(country),
    )

# Empty essential field → row unique to itself via per-row sentinel
if not all([trademark, app_no, country]):
    return ('sentinel', row_num, ...)
```

### 3.7 Status splitting (lines 244-250)

```python
# First line of multi-line status field matched against status_types
first_line = (raw_status or '').split('\n', 1)[0].strip()
status_id = _match_status_case_insensitive(first_line, status_types)
```

unmatched → `report.new_statuses` for UI display.

### 3.8 Date parsing (lines 430-444)

```python
parsed = to_date(value)
if parsed is None and value not in (None, ''):
    # CLI-21 surface: 'TBD', 'pending', 'N/A' interpreted as empty
    if _is_placeholder(value):
        warnings.append(f"row {row_num}: '{value}' interpreted as empty")
    else:
        # Add to fixable_items for UI to fix
        fixable_items.append(WarningItem(row_index, field, value, 'unparseable date', display_row_num, case_trademark))
        row[field] = None
```

### 3.9 exp_date_is_na = 0 if deadline present else 1 (line 698)

automatic flag based on deadline presence.

### 3.10 KNOWN TRADE-OFF (lines 557-573)

atomic snapshot fallback chooses **AVAILABILITY over fail-fast**:
- لو exception على capture → continue with legacy per-role lookup (no snapshot، no writer guard).
- TRIPWIRE: لو metadata churn causes "wrong column" data loss → flip availability branch إلى raise.

### 3.11 TRIPWIRE: date_fields not part of atomic snapshot (lines 533-535، 570-573)

date_fields consumed during validate ONLY. لا stored or checked by writer.
- لو imports report "wrong date format in changed column" → extend atomic snapshot لـ include date_fields.

## 4. القواعد والضمانات

### 4.1 F-005 scope-aware
**الضمان**: cross-workspace import correct.

### 4.2 F-017 atomic snapshot
**الضمان**: writer detects metadata churn between validate + write.

### 4.3 F-21 row_num stable
**الضمان**: display row numbers always match original Excel.

### 4.4 F-30 origin namespace
**الضمان**: per-row sentinels لا تَتصادم between existing + incoming.

### 4.5 CLI-21 placeholder surface
**الضمان**: user sees "TBD interpreted as empty" notice.

### 4.6 G-4 tuple shape consistency
**الضمان**: _make_key sentinel matches normal key shape.

### 4.7 Atomic snapshot fallback availability
**Trade-off**: prefer continue without guard vs fail-fast.
**Tripwire**: re-evaluate لو metadata churn causes data loss.

## 5. الـ Edge cases المُعالَجة

- Empty rows → skipped.
- No trademark_name role column → invalid[].
- Empty app_no → aggregate warning after loop.
- Date parse failure → warning + fixable_items + value=None.
- Duplicate within file → marked _duplicate_of_row.
- Duplicate in DB → marked _existing_case_id.
- Unmatched status names → new_statuses[].
- Per-row sentinels (empty essential field) → unique to itself.
- Status with newlines → first line matched.
- Date fields dynamic → fallback to hardcoded.
- Placeholder values ('TBD', 'pending') → CLI-21 surface.
- Cross-workspace metadata → F-005.

## 6. التَعقيدات

- 853 سطر.
- 3-stage pipeline.
- Atomic snapshot + generation = subtle coordination.
- Fallback availability trade-off documented.
- date_fields excluded from snapshot = TRIPWIRE.

## 7. كسور الحدود

### 7.1 import_validator → status_db، cases_db، column_meta_db (Repository)
- get_all() reads. acceptable لـ validation pipeline.

### 7.2 import_validator → utils.date_utils
- to_date()، clean_deadline().

### 7.3 import_validator → utils.exceptions
- catches ImportValidationError.

### 7.4 No DB writes
- pure validation. role model.

## 8. الدليل المختصر

**File**: `modules/import_validator.py` (853 سطر).
**Public**: validate، apply_corrections، WarningItem، ImportReport.
**Markers**: F-005، F-017، F-21، F-30، G-4، CLI-21، TRIPWIRE (lines 533-535، 570-573).
**No state**: per-call seen_keys + new_statuses_set.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- 3-stage pipeline (fetch → process → aggregate).
- F-005 scope-awareness.
- F-017 atomic snapshot + generation guard.
- F-21 row_num stability.
- F-30 origin namespace.
- CLI-21 placeholder surface.
- Date fields detection + fallback.
- Pure validation (no writes).

### 9.2 ما لا يَنتقل بشكله الحالي
- 853-line single file.
- date_fields excluded from snapshot (TRIPWIRE).
- Availability fallback (TRIPWIRE).

### 9.3 ما هو غير مَحسوم
- شَكل الـ pipeline (3-stage hardcoded vs declarative rules).
- شَكل الـ duplicate detection (key tuple vs hash).
- شَكل الـ snapshot guard (generation vs version vs hash).
- شَكل الـ date parsing fallback.
