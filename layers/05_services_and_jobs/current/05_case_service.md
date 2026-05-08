# 05 — Case Service (`case_service.py`)

## 1. الغرض

`modules/case_service.py` (568 سطر) = transactional façade لـ case CRUD orchestration. ينفذ multi-step Save (insert/update + file copy + history log + event publish) بحيث UI لا يَرى partial state.

## 2. الفكرة الأساسية

### 2.1 Single responsibility
orchestrate multi-step Save. UI calls one function، gets one SaveResult.

### 2.2 No automatic rollback on file failure (intentional)
- DB row authoritative.
- File copy failures → aggregate في `SaveResult.file_warnings`.
- Justification: user لا يَفقد work لو file copy fails.

### 2.3 Multi-step orchestration
```
create_case:
  ├── cases_db.insert_case(scope) → case_id, version
  ├── F-22: read real version from inserted row (NOT hardcode 1)
  ├── file_specs loop:
  │     ├── upload_staging.stage_for_upload (لو remote)
  │     ├── file_manager.copy_logo / copy_attachment
  │     └── pending_updates[col] = filename
  ├── general_files loop:
  │     └── file_manager.copy_files
  ├── F-21: batched cases_db.update_case(pending_updates) [single update]
  ├── history_db.log(INSERT) [best-effort]
  ├── event_bus.publish(CASE_ADDED) [best-effort]
  └── return SaveResult(case_id, version, file_warnings)
```

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
@dataclass
class FileSpec:
    src_path: str
    kind: str  # 'logo' | 'attachment' | etc.
    subfolder: str | None = None
    column_role: str | None = None

@dataclass
class SaveResult:
    case_id: int
    version: int
    file_warnings: list[str]

def create_case(fields, file_specs, general_files, scope=None) → SaveResult
def update_case(case_id, fields, original_version, file_specs, general_files, old_case, scope=None) → SaveResult
```

### 3.2 CR-3 file-spec chain version threading (lines 336-341)

```python
current_version = inserted_version  # from F-22
for spec in file_specs:
    filename = file_manager.copy_X(...)
    pending_updates[col] = filename
# F-21: ONE update_case call instead of N
new_case_id, new_version = cases_db.update_case(
    case_id, pending_updates, current_version, scope=scope
)
```

### 3.3 F-22 real version read (lines 177-184)

Pre-fix: hardcoded version=1 على first update after insert → OCC retry storm.
Post-fix: read real version من freshly inserted row.

### 3.4 F-21 batched file column writes (lines 356-401)

```python
pending_updates = {}
for spec in file_specs:
    if spec.kind == 'logo':
        filename = file_manager.copy_logo(...)
        col = column_meta_db.get_column_for_role_safe('logo', scope)
        pending_updates[col] = filename
    elif spec.kind == 'attachment':
        ...

# Single update — not N updates
cases_db.update_case(case_id, pending_updates, version, scope=scope)
```

Pre-fix: per-spec update_case → OCC conflicts under contention.
Post-fix: ONE update — atomic، no retry storm.

### 3.5 CLI-07 auto-clear deadline (lines 238-275)

لو `exp_date_is_na=True`، deadline field auto-cleared.
- ensures consistency: لا case with `is_na=True + days != None`.
- column resolved via `column_meta_db.get_column_for_role_safe('deadline', scope)`.
- F-008 fallback: hardcoded names على exception.

### 3.6 F-008 column resolution per scope (lines 161-174)

```python
try:
    tm_col = column_meta_db.get_column_for_role_safe('trademark_name', scope)
except Exception:
    tm_col = 'trademark_name'  # hardcoded fallback
```

Used للـ diagnostic logging + exception messages.

### 3.7 CLI-14 / CAS-01 compensating delete (lines 414-473)

```python
try:
    cases_db.update_case(case_id, pending_updates, version)
except DatabaseError:
    # File copy succeeded but DB update failed
    # Compensating delete: remove orphan files
    failed_paths = []
    for col, filename in pending_updates.items():
        try:
            file_manager.delete_file_in_case(case_id, filename)
        except Exception as e:
            failed_paths.append(f"{filename}: {e}")
    
    # CAS-01: surface remaining undeleted in warnings
    if failed_paths:
        result.file_warnings.append(
            f"orphan files NOT removed: {failed_paths[:5]}…"
        )
    raise
```

### 3.8 History best-effort (lines 494-524)

- `history_db.log` called لو `old_case` snapshot provided.
- Caught errors logged at ERROR.
- DOES NOT block save (Issue 005 note).

### 3.9 Event publish best-effort (lines 565-568)

- `event_bus.publish` exception logged at ERROR.
- save path continues.

### 3.10 Issue 005 note (lines 494-507, 527-534)

History uses legacy best-effort path (no transactional `conn=`) because:
- case row already committed before history runs.
- لو history fails، DB row still authoritative.

## 4. القواعد والضمانات

### 4.1 DB row authoritative
**الضمان**: file failure لا يُلْغي work في DB.
**لو ضاع**: user يَفقد case + files together.

### 4.2 F-22 real version
**الضمان**: لا OCC retry storm على first update.

### 4.3 F-21 batched updates
**الضمان**: file specs → single update_case.
**لو ضاع**: N updates → contention على concurrent saves.

### 4.4 CR-3 chain
**الضمان**: version threaded forward — fresh version per iteration.

### 4.5 CLI-07 auto-clear deadline
**الضمان**: لا inconsistent case (is_na=True + days != None).

### 4.6 CLI-14 / CAS-01 compensating delete
**الضمان**: orphan files removed على DB update failure.
**Surface**: undeleted files reported في warnings (max 5 + "…").

### 4.7 History/event best-effort
**الضمان**: save لا يَفشل لو history/event fails.
**Trade-off**: audit + UI refresh قد يَضيع، لكن DB safe.

### 4.8 F-008 column fallback
**الضمان**: column meta failure لا يُحَطِّم save.

## 5. الـ Edge cases المُعالَجة

- Stale version على first update → F-22.
- File copy succeeds + DB update fails → CLI-14/CAS-01.
- File kind unknown → log ERROR + skip + warning.
- Column meta dynamic per scope → F-008 fallback.
- History write fails → caught + logged + continue.
- event_bus publish fails → caught + logged + continue.
- general_files copy fails → accumulated warnings.
- exp_date_is_na=True + deadline present → CLI-07 auto-clear.
- Insert succeeds + version stale → F-22 read real.

## 6. التَعقيدات

- 568 سطر — moderate.
- Multi-step orchestration with partial failure handling.
- File-spec chain + version threading subtle.
- Compensating delete = best-effort.
- Issue 005: history transactional semantics deferred.

## 7. كسور الحدود

### 7.1 case_service → cases_db (Repository)
- Direct CRUD calls. acceptable لأنها orchestration.

### 7.2 case_service → file_manager + upload_staging
- Cross-cutting integration (file ops).

### 7.3 case_service → history_db (Repository)
- audit log writes.

### 7.4 case_service → column_meta_db (Repository)
- F-008 per-scope column resolution.

### 7.5 case_service → event_bus
- publishes CASE_ADDED / CASE_UPDATED.
- acceptable cross-cutting.

### 7.6 case_service → utils.exceptions
- catches DatabaseError.

## 8. الدليل المختصر

**File**: `modules/case_service.py` (568 سطر).
**Public**:
- `create_case(fields, file_specs, general_files, scope)` — line 121.
- `update_case(case_id, fields, original_version, file_specs, general_files, old_case, scope)` — line 195.
- `FileSpec` (lines 73-95).
- `SaveResult` (lines 98-114).
**Markers**: CR-2، CR-3، HI-5، F-008، F-21، F-22، CLI-07، CLI-14、CAS-01، Issue 005.
**State**: لا module-level globals.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- DB-row-authoritative model.
- F-22 real version read.
- F-21 batched file column writes.
- CR-3 version threading.
- CLI-07 auto-clear deadline.
- CLI-14/CAS-01 compensating delete + surface failures.
- F-008 column fallback.
- History/event best-effort.

### 9.2 ما لا يَنتقل بشكله الحالي
- File-spec chain orchestration may evolve.
- Compensating delete = best-effort (qualifies as KNOWN LIMITATION).

### 9.3 ما هو غير مَحسوم
- شَكل الـ orchestration (façade vs saga vs orchestrator service).
- شَكل الـ partial failure handling.
- هل history transactional يُضاف (Issue 005)؟
- شَكل الـ FileSpec dataclass (typed channel vs generic).
