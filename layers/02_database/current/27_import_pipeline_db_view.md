# 27 — Import Pipeline من زاوية DB

> **الغرض**: تحليل `import_validator.py` (853) و `import_writer.py` (1,214) **من زاوية الـ Database**.
> **النطاق**: ما يقرآنه من DB، ما يكتبانه، تَجاوُز Repositories، duplicate rules، validation، السلوكيات التي يَجب نقلها.

---

## 1. الـ Pipeline (نظرة كلية)

```
excel_importer (read .xlsx file)
        │
        ▼  list[dict]
import_validator.validate(rows, scope)
        │  capture (essential_mapping, cache_generation) — F-017 atomic
        │  read from DB:
        │    - cases_db.get_all_keys(scope) → existing duplicate keys
        │    - status_db.get_all() → status_types
        │  classify rows: new / duplicate / invalid + WarningItems للـ fixable dates
        ▼  ImportReport
import_writer.write(report, on_duplicate, progress_callback, scope)
        │  pre-import backup (BACKUPS_DIR أو %TEMP% fallback)
        │  verify cache_generation_at_capture == current
        │  single BEGIN IMMEDIATE wrapping ALL batches
        │  write directly via conn.execute() (bypass cases_db.insert_case)
        │  publish IMPORT_COMPLETED
        ▼  WriteResult
UI: Toast "N inserted، M updated، K skipped"
```

---

## 2. ما يَقرأه `import_validator` من DB

### 2.1 المصادر

- `cases_db.get_all_keys(scope)` — لمعرفة existing duplicate keys.
- `status_db.get_all()` — لـ matching status_types names من Excel rows.
- `column_meta_db.get_all(scope)` — لمعرفة date columns + user columns.
- `column_meta_db.get_essential_mapping_with_generation(scope)` — F-017 atomic snapshot.

### 2.2 ما لا يَكتبه

- لا writes أبداً. validator نقي.
- يُنشئ ImportReport — DTO فقط.

### 2.3 الـ snapshot في `ImportReport`

```python
essential_mapping_snapshot: dict[str, str] | None = None
cache_generation_at_capture: int | None = None
```

- يُلتَقط في validate() عبر F-017 atomic snapshot.
- يُسَلَّم لـ import_writer عبر الـ ImportReport.
- import_writer يُؤَكّد `cache_generation_at_capture == current_generation` قبل أي write — mismatch = abort.

---

## 3. ما يَكتبه `import_writer`

### 3.1 الـ Tables المُتَأَثّرة

| Table | العملية |
|-------|---------|
| `cases` | INSERT للـ new، UPDATE للـ duplicates (مع on_duplicate=update) |
| `status_types` | INSERT لـ statuses جديدة (لو status name غير معروف) |
| `history_log` | INSERT لكل INSERT/UPDATE — audit row |

### 3.2 التَجاوز للـ Repositories

`import_writer` **يَتجاوز** `cases_db.insert_case` و `cases_db.update_case`. الأسباب موثَّقة:

> "Documented exception to the 'no SQL outside _db.py' principle: This file writes SQL directly via conn.execute() into status_types, cases, and history_log. Reason: the functions in *_db.py perform their own commit — they cannot be used inside an external transaction."

### 3.3 الـ implications للسلوك

#### (أ) **Validation duplicated**
- cases_db.insert_case يَفعل `_validate_case_fields` + `_normalize_deadline_fields` + `_check_whitelist`.
- import_writer يَفعَل validation **مَستقلة** قبل الـ write.
- **خطر**: لو cases_db تَتغير (مثلاً، أضاف check جديد)، import_writer قد لا يُحَدَّث.

#### (ب) **fts_retry duplicated**
- cases_db يَستخدم `fts_retry` decorator-style.
- import_writer يَستخدم `_is_fts_error` + manual rebuild call.
- نفس الـ pattern، implementations مختلفة.

#### (ج) **Audit duplicated**
- cases_db يَستدعي `history_db.log` (مع DB-03 transactional mode).
- import_writer يَكتب history_log INSERT مباشرة.
- نفس الـ schema، paths مختلفة.

---

## 4. Atomicity Contract — CR-01

### 4.1 المبدأ

> "The entire import runs inside a single BEGIN IMMEDIATE ... COMMIT. If any batch fails — or the user cancels — the whole transaction is rolled back and zero rows are written."

### 4.2 لماذا

- import = high-stakes (آلاف rows).
- partial import = corrupted state صعب التَنظيف.
- user expectation = "all or nothing".

### 4.3 الـ batch loop وغرضه

```
single BEGIN IMMEDIATE
  for chunk in chunks:
    write chunk
    progress_callback(chunk_index, total)
  
  لو cancellation requested: ROLLBACK
  لو exception: ROLLBACK + raise ImportFailedError
COMMIT
```

> **مهم**: الـ batches موجودة لـ:
> - progress reporting.
> - memory locality (لا تَحمل كل rows في memory دفعة واحدة).
> 
> ليست لـ transaction boundaries.

---

## 5. Pre-Import Backup — F-38

### 5.1 السلوك

- قبل الـ BEGIN IMMEDIATE، نَأخذ `conn.backup` إلى `BACKUPS_DIR / pre_import_<timestamp>.db`.
- لو الـ primary path فشل (disk full، AV exclusion، ACL): fallback إلى `%TEMP% / TrademarkMonitor`.
- لو الاثنان فشلا: `BackupRequiredError` — abort قبل أي write.

### 5.2 لماذا إجباري

> "An import without a backup has no rollback path; any data corruption introduced by the import becomes permanent."

### 5.3 الـ relationship مع CR-01

- CR-01 (atomic rollback) = **primary** safety.
- pre-import backup = **secondary** insurance لو شيء كارثي يَحدُث (DB engine bug، storage corruption).
- backup يُحفَظ بَعد import ناجح أيضاً — للـ audit trail / restore-to-earlier.

---

## 6. Duplicate Detection Rules

### 6.1 الـ key (3-tuple)

```
(LOWER(TRIM(trademark_name)), LOWER(TRIM(app_no)), LOWER(TRIM(country)))
```

- column names من essential roles per scope (F-005).
- empty / None / NULL values → row فريد بنفسه (matches DB unique index NULLIF behavior).

### 6.2 الـ duplicate check

#### (أ) **في الـ DB**
- `cases_db.get_all_keys(scope)` يَرجع الـ keys الموجودة.
- validator يَبني `existing_keys: set` ويَفحص كل row.

#### (ب) **داخل الـ file**
- إذا row#1 و row#5 في الـ file نفسه لهما نفس الـ key → row#5 يُسَمَّى "internal duplicate"، يُعَامَل كـ skipped.
- يَمنع import يَنشئ duplicates داخل نفسه.

### 6.3 الـ on_duplicate options

```
'skip'    → الـ duplicates لا تُكتَب
'update'  → الـ duplicates تُحَدِّث الـ existing rows (UPDATE)
```

### 6.4 الـ STRICT semantics

- duplicate = exact match على الـ 3-tuple.
- whitespace + case-insensitive — يَمنع false-negatives من user input variation.
- empty strings = NULL (NULLIF) — row مع empty trademark_name لا يُعَدّ duplicate لأي شيء.

---

## 7. Validation Rules في `import_validator`

### 7.1 الـ classification

```
new        → row جديد، valid، يُكتَب
duplicate  → row موجود، يُعَامَل حسب on_duplicate
invalid    → row corrupted (e.g. empty trademark_name) → يُسْتَثْنَى
new_status → status name من Excel غير موجود في status_types
```

### 7.2 الـ fixable WarningItems

- date columns تُحاول parsing.
- لو فشل: `WarningItem(row_index, field_name, original_value, reason)`.
- UI Issue Inspector يَعرضها للـ user — user يُصَحِّح يدوياً.
- بعد الـ corrections، `apply_corrections(rows, corrections)` يُعيد بناء الـ ImportReport.

### 7.3 الـ status matching

- case-insensitive match على status_types.name (الـ schema الآن `COLLATE NOCASE`).
- لو status name غير موجود: تُضاف إلى `new_statuses` للـ display only.
- import_writer يُنشئ الـ statuses الجديدة عند الـ write (لو user وافق).

### 7.4 _clean_country, _clean_deadline, _process_date_field

- normalization helpers — يُحَوِّلون whitespace، newlines، formats مختلفة.
- shared مع cases_db عبر `utils.date_utils`.

### 7.5 F-021 — exclude internal markers

`_row_num`، `_raw_status`، `_resolution` لا تُعالَج كـ user fields. تَبقى internal للـ pipeline.

---

## 8. Status Name Validation (F-15)

### 8.1 _clean_status_name

```
- Strip whitespace
- Reject > 100 chars
- Reject NULL bytes / control chars (F-15: SQLite drivers قد يَقتطعونها بصمت)
- Allow letters, digits, spaces, hyphens, Arabic chars
```

### 8.2 لماذا restrictive

- status names تَظهر في UI، queries، notifications.
- corrupt names تَكسر downstream logic.

---

## 9. Whitelist Enforcement

### 9.1 `_get_allowed_fields(scope)` (= `cases_db._ALLOWED_CASE_FIELDS(scope)`)

- diagonal whitelist من column_meta_db dynamically.
- import_writer يَستخدمه لـ silently drop unknown fields.

### 9.2 الـ silent drop

- `_prepare_insert_fields(row, status_id)` يَفلتر row dict ضد الـ whitelist.
- fields غير whitelisted تُسْقَط بدون warning.
- **التداعي**: لو column meta لم تُحَدَّث، rows من Excel ذات columns جديدة تُفْقَد بصمت.

---

## 10. F-017 Generation Guard في `import_writer`

### 10.1 السلوك

```
write(report, ...):
    لو report.cache_generation_at_capture is not None:
        current_gen = column_meta_db._cache_generation
        لو current_gen != cache_generation_at_capture:
            raise ImportFailedError(
                'Column metadata changed between validation and write — '
                'aborting to prevent rows landing in wrong columns'
            )
    ... proceed with write ...
```

### 10.2 لماذا

- متَى المستخدم يَفعَل validate() ثم settings_window يَغَيِّر essential role قبل write() → mapping تَغَيَّر.
- بدون الـ guard، import يَكتب في columns مختلفة عن المتَوَقَّع — silent corruption.
- مع الـ guard، import يَفشل بصراحة → user يُعيد validate.

---

## 11. السلوكيات التي يَجب أن تَنتقل للـ future

### 11.1 لا تتنازل عنها

1. **CR-01 atomicity**: single BEGIN IMMEDIATE wrapping all batches.
2. **Pre-import backup إجباري** — abort لو فشل.
3. **F-017 generation guard**: validate + write same metadata.
4. **Duplicate detection على 3-tuple** بـ NULLIF semantics.
5. **Status name validation** (no NULL bytes، length cap).
6. **WarningItems للـ fixable dates** — user-driven correction loop.
7. **Atomic single-tx لكل من cases + statuses + history**.
8. **on_duplicate options**: skip / update — explicit user choice.
9. **scope plumbing عبر كل الـ pipeline** (F-005).

### 11.2 يُمكن إعادة تصميمها

- **التَجاوز للـ Repositories** — duplication غير مطلوبة لو services / repos تَدعم external transactions.
- **batch loops للـ progress** — قد تُسْتَبدَل بـ streaming/cursor.
- **WarningItems كـ in-memory list** — قد تُسْتَبدَل بـ persisted draft.
- **`_ALLOWED_CASE_FIELDS` كـ function alias** — code smell.

---

## 12. Bugs تاريخية مهمة

- **Pre-F-017**: import-time mapping snapshot غير atomic → rows في wrong columns صامتاً.
- **Pre-F-38**: backup failure لم يُوقف import → no rollback path → permanent corruption.
- **Pre-CR-01**: kل batch كان tx مستقل → partial imports.
- **Pre-F-15**: status names مع NULL bytes → SQLite truncation → status table corruption.
- **Pre-F-021**: internal markers (`_row_num`) عُولِجَت كـ user fields → type errors downstream.
- **Pre-F-005**: scope = active فقط → cross-workspace import يَكتب في wrong scope.

---

## 13. الكسور الحدودية في الـ Import Pipeline

1. **import_writer يَتجاوز cases_db** (validation + audit + fts_retry duplicated).
2. **import_validator يَستهلك cases_db.get_all_keys** (Read-side OK، لكن tight coupling).
3. **import_writer يَكتب history_log مباشرة** (يَتجاوز history_db.log).
4. **import_writer يُنشئ status_types** (يَتجاوز status_db.add).
5. **import_validator يَستهلك column_meta_db.get_all + get_essential_mapping_with_generation** (read-side، essential).
6. **import_writer يَستخدم BACKUPS_DIR / %TEMP%** (filesystem coupling).

---

## 14. الخلاصة

- import pipeline = **highest-stakes write path** — atomicity حرج.
- التَجاوز للـ Repositories متَعَمَّد لكنه يُنشئ duplication.
- 9 ضمانات load-bearing يَجب أن تَنتقل.
- 6+ bugs تاريخية = invariants خفية.
- F-017 generation guard = نموذج لـ "fail-loud لو state تَغَيَّر بين plan والـ execute".
- pre-import backup = secondary insurance، لكن إجباري.
