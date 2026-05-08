# 13 — Record Form (Add / Edit Case)

## 1. الغرض

`ui/redesign/record_form.py` (1,176 سطر) — modal للـ insert/edit case واحدة. front door للـ manual input.

## 2. الفكرة الأساسية

Two modes في class واحدة:
- **Add** (`case=None`): all fields empty → insert + log INSERT + publish CASE_ADDED.
- **Edit** (`case=dict`): pre-populated → update_case (OCC) + log UPDATE (changed fields only) + publish CASE_UPDATED.

dynamic form generation من `column_meta_db.get_all()`.

## 3. السلوكيات الموجودة

### 3.1 Form generation (`_build_form_fields`)

```python
for m in column_meta_db.get_all():
    name = m['column_name']
    label = m['display_name']
    type = m['column_type']  # text | date | integer | boolean
    role = m['essential_role']
    
    if role == 'trademark_name':
        label += ' *'  # required marker
    
    if type == 'date':
        widget = 'date'
        label = f'{display} (YYYY-MM-DD)' لو role != 'trademark_name'
    else:
        widget = 'entry'
    
    justify = 'right' لو 'comment' أو 'observation' في name (للـ Arabic)
```

النَموذج يُعَيَّد بناءه عند COLUMNS_CHANGED.

### 3.2 Save flow (Add)

```
_on_save → _collect_fields → _validate_fields
  → cases_db.insert_case(fields)
  → history_db.log(INSERT)
  → handle attachments (file_manager.attach_files)
  → event_bus.publish(CASE_ADDED)
  → close
```

### 3.3 Save flow (Edit)

```
_on_save → _collect_fields → _validate_fields
  → cases_db.update_case(case_id, changed_fields, original_version)
    → on OCC conflict (DatabaseError):
        → display "Edited externally" message
        → form stays open
        → user can re-fetch + retry
  → history_db.log(UPDATE) — for each changed field
  → handle attachments (add/remove)
  → event_bus.publish(CASE_UPDATED)
  → close
```

### 3.4 Optimistic Concurrency Control

- `_original_version` saved عند open.
- `update_case(case_id, fields, original_version)` يَفحص.
- conflict → DatabaseError → user notified.

### 3.5 Attachment handling

- `FileSpec` dataclass من `utils.rpc_types`.
- `file_manager.attach_files(case_id, file_specs)` → copies files إلى `case_files/<id>/`.
- list of attachments visible في form.
- per-attachment: open / remove buttons.
- F-038: `FileSpec` يُسْتَورد من `utils.rpc_types` لا من `case_service` لتَجنّب proxy issues في client mode.

### 3.6 Validation rules

- Required: trademark_name (essential role).
- Date format: YYYY-MM-DD (`validate_deadline_value`).
- Status: must select (no placeholder).
- exp_date_is_na: checkbox — لو checked، deadline disabled.
- max length: 500 chars per text field default.
- Whitespace stripped.

### 3.7 Status dropdown

dynamic من `status_db.get_all()`. Placeholder: `_STATUS_PLACEHOLDER = '— Select Status —'`.
على submit مع placeholder: validation error.

### 3.8 N/A toggle

`exp_date_is_na` checkbox:
- checked → deadline field disabled + cleared.
- unchecked → deadline editable.
- DB constraint: deadline IS NOT NULL OR exp_date_is_na=1.

### 3.9 Right-justify Arabic fields

fields containing 'comment' أو 'observation' في name → `justify='right'`. للـ Arabic content.

## 4. القواعد والضمانات

### 4.1 OCC enforced
كل edit مع version. conflict = visible error، لا silent overwrite.

### 4.2 Required field validation client-side قبل DB
trademark_name empty → error قبل API call.
deadline + exp_date_is_na inconsistency → error.

### 4.3 attachment failure non-fatal
لو attach files فشل بعد insert نَجح، الـ case لا تُلغى. user يُعالج attachments manually.

### 4.4 history_log per changed field (لا عَلى الـ row whole)
edit يُعَيِّن 3 fields → 3 audit rows.

### 4.5 No SQL direct
يَستورد from cases_db, history_db, status_db, column_meta_db, file_manager — عبر Repos. لا SQL مباشرة.

### 4.6 dynamic form rebuild على COLUMNS_CHANGED
لو user يُغَيِّر column structure أثناء form مفتوحة، form لا تَتعَيَّد بناؤها automatically (يَحتاج re-open).

## 5. الحالات الخاصة والـ edge cases

### 5.1 case soft-deleted أثناء edit
user يُحَرِّر، آخر يَحذف، user يَضغط Save:
- update_case rowcount=0 (deleted_at filter).
- DatabaseError → "Case has been deleted".

### 5.2 attachment file moved/deleted
file_manager يُلتَقط FileNotFoundError → log + user message "File no longer available".

### 5.3 invalid date input
validate_deadline_value يَرفع → form يَعرض error tooltip.

### 5.4 Text overflow
text fields = QLineEdit. paste كبير لا يَتجاوز maxLength. لا multiline.

### 5.5 row محذوف ثم restored
case dict يَكون في cache. لو deleted ثم restored، edit قد يَستخدم stale snapshot. publish CASE_RESTORED → main_window reloads.

### 5.6 dynamic columns للـ same case في scope مختلف
لو case في scope='trademarks'، edit يَستخدم column_meta(trademarks) لـ display_names. لو user يَنتقل إلى scope='law' دون إغلاق form، الـ form lo refresh — يَعرض labels قديمة.

## 6. المشاكل أو التعقيدات

### 6.1 الحجم: 1,176 سطر
form generation + validation + save flows + attachment management + status dropdown = كبيرة.

### 6.2 form لا تُحَدَّث بعد metadata changes في real-time
COLUMNS_CHANGED أثناء form مفتوحة لا يُعَيِّد بناء form. لو user تركها مفتوحة لساعة بينما admin يُغَيِّر columns، الـ widgets قد لا تَطابق DB schema.

### 6.3 attachment failure messaging
لو 5 files attach، 3 نَجحت، 2 فشلت → user يَرى rule single message. لا per-file feedback.

### 6.4 case_service vs cases_db: kلاهما مَستخدَم
يَستورد `from modules import case_service, cases_db`. inline edits → cases_db (تَجاوز service). attachments → file_manager. orchestration mixed.

## 7. الكسور الحدودية

- `from modules import case_service, cases_db, column_meta_db, file_manager, status_db` — UI ↔ Repositories مباشرة + service.
- `from utils.rpc_types import FileSpec, SaveResult` — لـ data classes.
- `from utils.date_utils import to_date, validate_deadline_value` — utilities.
- `from utils.exceptions import DatabaseError, ImportValidationError` — exceptions.

## 8. الدليل المختصر

- الملف: `ui/redesign/record_form.py` (1,176 سطر).
- Class: `RecordForm(BaseWindow)`.
- Helper: `_build_form_fields` (dynamic from column_meta).
- Methods: `_on_save`، `_collect_fields`، `_validate_fields`، `_save_new`، `_save_edit`، `_log_changes`، `_handle_attachments`.
- Constants: `_STATUS_PLACEHOLDER`، `_DEFAULT_MAX_LENGTH=500`.
- Markers: F-038 (FileSpec from rpc_types).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Two modes (Add/Edit) في abstraction واحدة**.
- **OCC enforced** + visible conflict error.
- **per-changed-field audit logging**.
- **dynamic form generation** من column_meta.
- **attachment-failure-non-fatal**: الـ case insert/update يَستمر.
- **Required marker (*)** على trademark_name.
- **N/A toggle** يُعَطِّل deadline.
- **Right-justify Arabic** للـ comment/observation.

### 9.2 ما لا يَجب نسخه
- form rebuild على COLUMNS_CHANGED غير real-time.
- mixed cases_db + case_service usage.
- attachment per-file feedback غائب.
- inline `_build_form_fields` heuristic — يَنتقل إلى declarative form schema.

### 9.3 الـ open questions
- form auto-save draft؟
- multi-tab edit (compare 2 cases جنباً إلى جنب)؟
- preview قبل save (diff for edits)؟
- attachment upload progress?
- inline image preview للـ logo column?
