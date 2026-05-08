# 14 — Import Window

## 1. الغرض

`ui/redesign/import_window.py` (2,537 سطر) — workflow Excel import. ثاني أكبر window في الـ redesign.

## 2. الفكرة الأساسية

import workflow متعدد المراحل:
1. file picker (.xlsx).
2. read + parse via `excel_importer`.
3. column mapping UI (Excel column → app field).
4. detect date columns (confident vs suspicious — F-039).
5. validate via `import_validator`.
6. issue inspector (لو fixable items) — `ImportIssueInspector`.
7. preview + confirmation.
8. write via `import_writer`.
9. progress bar + result toast.

## 3. السلوكيات الموجودة

### 3.1 Stage 1: File pick

`QFileDialog` → `.xlsx` only. file size cap (`SystemKeys.MAX_EXCEL_MB`، default 50).

### 3.2 Stage 2: Column mapping

- column dropdowns: Excel columns → app fields (whitelist via `column_meta_db.get_allowed_fields(scope)`).
- saved mappings restored من `mapping_db.load_mapping()`.
- "auto-detect" يَستخدم heuristics (column name similarity).
- على Save: `mapping_db.save_all(mapping)` للـ next time.

### 3.3 Stage 3: Date column detection (F-039)

`DetectedDateColumn` dataclass:
- `confidence`: confident / suspicious.
- `year_min` / `year_max`.
- `sample_count`.
- `suspicion_reason` (e.g. "median_year < 1970 — likely Excel serial mistake").

User يُؤكد suspicious columns عبر `_DateConfirmDialog`. confident تُسْتَخدَم تلقائياً.

### 3.4 Stage 4: Validation

`import_validator.validate(rows, scope)` → `ImportReport`:
- new (sad to write).
- duplicate (decide on_duplicate behavior).
- invalid (skipped).
- new_statuses (need creation).
- warnings (text).
- fixable_items (date parse failures).
- essential_mapping_snapshot + cache_generation_at_capture (F-017).

### 3.5 Stage 5: Issue Inspector (إذا fixable)

`ImportIssueInspector` dialog (`import_issue_inspector.py`):
- per-WarningItem: original value + correction input.
- bulk apply.
- skip-fixable button.
- على Apply: `apply_corrections(rows, corrections)` → updated ImportReport.

### 3.6 Stage 6: Preview + Confirmation

- counts: "X new، Y duplicate، Z invalid".
- on_duplicate radio: skip / update.
- new_statuses confirmation list.
- "Confirm Import" button.

### 3.7 Stage 7: Write

`import_writer.write(report, on_duplicate, progress_callback, scope)`:
- pre-import backup إجباري (BACKUPS_DIR or %TEMP%).
- F-017 generation guard.
- single BEGIN IMMEDIATE wrapping all batches.
- progress bar via callback.
- result: `WriteResult` (inserted، updated، skipped، statuses_added، backup_path).

### 3.8 Stage 8: Result toast

- success: "Imported X cases، updated Y، skipped Z. Backup at <path>".
- failure (`ImportFailedError`): rollback details + backup path.

### 3.9 Cancel mid-import

- Cancel button → request cancellation.
- import_writer يَتجاوب → rollback في الـ outer transaction.
- backup يَبقى على disk.

### 3.10 UI rename: "Legal Cases" instead of "Legal TM"

Scope label "Legal Cases" (renamed from "Legal TM"). DB scope value still 'law'.

## 4. القواعد والضمانات

### 4.1 CR-01 atomicity (من import_writer)
zero rows أو all rows. partial imports مستحيلة.

### 4.2 Pre-import backup إجباري (F-38)
لو backup فشل، abort قبل أي write. user fixes disk space / AV / ACL ثم retry.

### 4.3 F-017 generation guard
لو column_meta تَتغير بين validate و write، write يُلْفَظ مع رسالة واضحة. لا silent rows-in-wrong-columns.

### 4.4 Date detection user-confirmed (F-039)
suspicious columns لا تُسْتَخدَم بدون user approval. يَمنع 1900-01-XX dates من Excel serial misinterpretation.

### 4.5 mapping persistence per file
last mapping محفوظ. open import → dropdowns مَملوءة تلقائياً.

### 4.6 file size cap
> MAX_EXCEL_MB (default 50). يَمنع memory exhaustion.

### 4.7 duplicate detection بـ 3-tuple NULLIF
trademark_name + app_no + country (LOWER + TRIM). per-scope.

### 4.8 row deletion on import (F-feature)
import يَدعم "delete rows": rows في DB غير موجودة في Excel → يُمكن flagged لـ deletion. user يَختار.

## 5. الحالات الخاصة والـ edge cases

### 5.1 file format mismatch
.xls (legacy) أو .csv → rejected. message "Only .xlsx supported".

### 5.2 corrupted Excel file
`openpyxl` exception → caught → "File appears corrupted".

### 5.3 essential roles missing
لو user حذف essential role قبل import:
- whitelist لا يَحوي trademark_name.
- validate يَفشل بـ message واضحة.

### 5.4 Excel serial dates مع small integers
رقم 45 في column يَصير 1900-02-14 لو SQLite يَحوّله. F-039 detection: median_year < 1970 → suspicious → user confirms.

### 5.5 client mode + slow server
import write batches via RPC. progress bar يَتَحدَّث. timeout تحت circuit breaker.

### 5.6 duplicate trademark within file
"internal duplicates": row#3 = row#7 في same file. row#7 يُعَامَل كـ skipped.

### 5.7 new statuses requiring creation
لو Excel يَحوي status "Reviewing" غير موجود في status_types، user confirms creation. import_writer يُنشئ statuses أولاً ثم cases.

## 6. المشاكل أو التعقيدات

### 6.1 الحجم: 2,537 سطر
multi-stage workflow + dialogs + progress + cancellation = كبير جداً.

### 6.2 stage transitions غير explicit في state machine
flow يُتَحَكَّم به عبر method calls + flags. لو خطأ في step، الـ recovery قد يَكون منقوص.

### 6.3 Cancellation race
Cancel أثناء write batch:
- import_writer يَتلَقَّى flag.
- الـ current batch يُكَمل.
- ROLLBACK يَحدُث.
- لكن لو RPC slow، user يَرى progress freeze لثوانٍ قبل rollback.

### 6.4 preview محدود
preview يَعرض counts + new_statuses لكن **لا** يَعرض الـ rows الفعلية. user يَعتمد على trust.

### 6.5 Excel serial date heuristic قد يَخفق
median < 1970 = suspicious. لكن لو user actually has historic data من 1960، dates legit يُحْكَم عليها كـ suspicious.

## 7. الكسور الحدودية

- `from ui.base_window import BaseWindow` — clean.
- `from utils.column_names import sanitize_column_name` — utility.
- `from utils.setting_keys import Events, SystemKeys` — constants.
- يَستهلك `excel_importer` (read) + `import_validator` (validate) + `import_writer` (write) + `column_meta_db` + `mapping_db` + `status_db`.

> **ملاحظة معمارية**: هذا الـ window orchestrates عبر **Application Services** (excel_importer/validator/writer) — أنظف من main_window الذي يَستهلك repos مباشرة.

## 8. الدليل المختصر

- الملف: `ui/redesign/import_window.py` (2,537 سطر).
- Class: `ImportWindow(BaseWindow)`.
- Internal classes: `DetectedDateColumn` (dataclass)، `_DateConfirmDialog`.
- Stages: pick → map → detect dates → validate → fix issues → preview → write → toast.
- Markers: F-039 (date detection)، F-38 (backup)، F-017 (generation guard)، CR-01 (atomicity)، Snake.md 5.5 (default=No).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Multi-stage workflow** مع explicit user confirmation per stage.
- **Atomic write** (CR-01).
- **Pre-import backup إجباري** (أو equivalent rollback).
- **Generation guard على metadata** (F-017).
- **Date detection user-confirmed** على suspicious columns.
- **Mapping persistence** للـ user convenience.
- **File size cap** للـ memory bound.
- **Cancellation honored** with rollback.
- **Internal duplicates detection** within file.

### 9.2 ما لا يَجب نسخه
- 2,537 سطر في window واحدة — split إلى wizard pages أو state machine صريح.
- preview بدون row-level inspection.
- date heuristic hardcoded — قد يَكون configurable.

### 9.3 الـ open questions
- preview pageable للـ rows الفعلية؟
- import templates (preset mappings للـ common Excel sources)؟
- diff view بين new vs existing values قبل write؟
- progressive write (write batches as user confirms each)؟
- retry on transient failure (network)؟
