# 11 — Repository: cases_db.py

> **النطاق**: كل عمليات القراءة والكتابة على جدول `cases`.
> **الملف**: `modules/cases_db.py` — 2,404 سطر، أكبر repository.
> **الـ table**: `cases` (الجدول الرئيسي).
> **يَستورد من**: `modules.database` (Engine) + `utils.exceptions`، `utils.deadline_status`، `utils.date_utils`، `utils.setting_keys`.

---

## 1. الـ Sections في الملف

```
1. Module-level state (warned sets، _cycle_lock)
2. Helpers (_resolve_scope، _safe_col_re، _escape_like، _assert_safe_column_names)
3. Whitelist (dynamic via column_meta_db)
4. Threshold cache shims (subscribe_cache_refresh، refresh_threshold_cache)
5. Validation (_validate_case_fields، _normalize_deadline_fields، _check_whitelist)
6. Internal writers (_execute_update)
7. CRUD: insert_case، update_case، get_case_by_id، delete_case، undelete_case
8. Batch ops: delete_cases_batch، undelete_cases_batch، batch_update_field
9. Read APIs: get_all_with_status، count_cases، get_all_keys، get_filtered
10. Distinct values: get_distinct_column_values
11. Notification ops: mark_notified، mark_notified_batch، unmark_notified_batch، atomic_reset_notified
12. Soft-delete cleanup: purge_old_deletions، get_all_ids_including_tombstoned
13. Test helper: reset_all
```

---

## 2. Module-level State

### 2.1 `_warned_invalid_deadline: set[int]` (line 31)

```python
_warned_invalid_deadline: set[int] = set()
_MAX_WARNED_INVALID_DEADLINE: int = 10_000
```

يَتعقّب case IDs التي حُذِّر منها بشأن deadline غير صالح، **per session**. مَحدود بـ 10,000 لمنع نمو memory.

### 2.2 `_warned_null_id_once: bool` (line 36) — DB-17 FIX

```python
_warned_null_id_once: bool = False
```

once-per-session latch لرسالة "NULL id row" في `get_all_with_status`. بدون هذا، لو DB تالف فيه NULL ids، الـ UI refresh كل ثانية → log flood.

### 2.3 `_cycle_lock = threading.RLock()` (line 43) — C-2 / A-3

```python
_cycle_lock = threading.RLock()

def acquire_cycle_lock():
    return _cycle_lock
```

> **الغرض**: مَنع race بين midnight reset والـ check cycle.

السيناريو الـ race:
- 23:59:50 — check cycle يبدأ (يفحص cases للإشعار).
- 00:00:00 — midnight passes، `atomic_reset_notified` يَريد reset notified_today=0 على كل cases.
- 00:00:05 — check cycle ينتهي، يَفعَل `mark_notified` لـ cases التي قرأ.
- النتيجة: marks تَضيع (lost) أو تُطبَّق على اليوم الجديد (wrong day).

`logic.run_check_cycle` و `atomic_reset_notified` كلاهما يَأخذ هذا الـ lock.

---

## 3. Whitelist (Dynamic Column Validation)

### 3.1 `_get_allowed_fields(scope)` (line 97-109)

```python
def _get_allowed_fields(scope: str | None = None) -> frozenset:
    from modules import column_meta_db
    return column_meta_db.get_allowed_fields(scope)
```

- **Per-scope**: workspace `'trademarks'` مقابل `'law'` لها whitelists مختلفة.
- **Dynamic**: من `column_meta_db.get_allowed_fields()` (الذي يَقرأ من `column_meta` table).
- **التَطوّر التاريخي**: قبل v10، الـ whitelist كان hardcoded frozenset في الكود.

### 3.2 `_ALLOWED_CASE_FIELDS = _get_allowed_fields` (line 113)

Backward-compat alias. `import_writer.py` يَستورد هذا.

> **ملاحظة**: هذا alias لـ **function**، ليس frozenset. الـ caller يَجب أن يَستدعي `_ALLOWED_CASE_FIELDS()` بدل التعامل مع set مباشرة.

---

## 4. Validation Functions

### 4.1 `_assert_safe_column_names(fields)` (line 82)

```python
_SAFE_COL_NAME = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_]*$')

def _assert_safe_column_names(fields: dict) -> None:
    for k in fields:
        if not _SAFE_COL_NAME.match(k):
            raise DatabaseError(f'Unsafe column name rejected: {k!r}')
```

**Defense-in-depth** ضد SQL injection. الـ primary protection هو whitelist، هذا layer إضافي.

### 4.2 `_check_whitelist(fields, scope)` (line 207)

```python
def _check_whitelist(fields: dict, scope: str | None = None) -> None:
    allowed = _get_allowed_fields(scope)
    invalid_fields = set(fields.keys()) - allowed
    if invalid_fields:
        raise DatabaseError(
            f'Disallowed fields: {sorted(invalid_fields)}. '
            f'Note: field names are case-sensitive and must be lowercase. ...'
        )
```

R6-17 hint: error message يُذَكّر بأن الـ field names case-sensitive.

### 4.3 `_validate_case_fields(fields, scope)` (line 150)

يَتأكد:
- لو `deadline` و `exp_date_is_na` في الـ fields، يَجب يَكونوا متّسقين:
  - لو `deadline=None` و `exp_date_is_na=False` → خطأ.
  - لو `exp_date_is_na=True` و `deadline IS NOT None` → خطأ.
- `tm_col` (trademark name) لا يَكون فارغاً.

#### F-004 fix
الـ scope plumbed through. سابقاً كان يَستخدم active scope → cross-workspace edits قد يَستخدم `deadline_col` خاطئ.

#### F-08 fix
لو `deadline=None` فقط (بدون `exp_date_is_na` في fields)، الـ partial update يَقبل (الـ DB-level CHECK constraint يَتعامل).

### 4.4 `_normalize_deadline_fields(fields, scope)` (line 191)

يُنادي `utils.date_utils.normalize_deadline_field` لتوحيد صيغة التاريخ.

---

## 5. CRUD Operations

### 5.1 `insert_case(fields, *, scope=None) -> int` (line 278+)

التدفق:
1. `target_scope = _resolve_scope(scope)`.
2. `_check_whitelist(fields, target_scope)`.
3. `_normalize_deadline_fields(fields, target_scope)`.
4. `_validate_case_fields(fields, target_scope)`.
5. أَضف `scope` تلقائياً إلى fields.
6. `with write_lock:` (وإلا rpc_app يَأخذها بنفسه — F-21).
7. `INSERT INTO cases (...) VALUES (...)`.
8. `fts_retry` للحماية من FTS trigger failure.
9. ارجع `cursor.lastrowid`.

### 5.2 `update_case(case_id, fields, original_version, *, scope=None) -> bool` (line 385+)

**Optimistic Concurrency Control** (OCC) عبر `version` field.

التدفق:
1. validation (whitelist، normalize، validate).
2. `_execute_update(case_id, fields, original_version)`.
3. لو rowcount == 0:
   - بحث: هل الـ case موجود لكن version مختلف؟ → `OptimisticLockError`.
   - أم الـ case `deleted_at IS NOT NULL`? → `RecordDeletedError`.
4. ارجع True لو rowcount == 1.

### 5.3 `_execute_update(case_id, fields, original_version)` (line 225)

```python
with write_lock:
    conn = get_connection()
    set_clause = ', '.join(f'"{k}"=?' for k in fields.keys())
    params = (*fields.values(), case_id, original_version)
    sql = (
        f'UPDATE cases SET {set_clause}, version=version+1 '
        f'WHERE id=? AND version=? AND deleted_at IS NULL'
    )
    
    def _do():
        cursor = conn.execute(sql, params)
        conn.commit()
        return cursor.rowcount
    
    return fts_retry(_do, conn, f'_execute_update(id={case_id})')
```

#### Batch 01 / Snake.md 2.1 fix
`AND deleted_at IS NULL` يَمنع save على tombstone. بدونه، edit يَختفي عند undelete.

#### F-21 — write_lock في الـ data layer
يَضمن standalone mode نفس الـ serialization كَ server mode (حيث `rpc_app._dispatch_sync` يَأخذ write_lock).

#### F-15 — RLock
الـ write_lock = `RLock` لذا server callers الذين يَحملون already (من `_dispatch_sync`) لا يَخلقون deadlock.

### 5.4 `get_case_by_id(case_id) -> dict | None` (line 519+)

JOIN مع `status_types` للحصول على computed fields (status name، color).

### 5.5 `delete_case(case_id) -> dict | None` (line 561+) — Soft Delete

Soft delete: `UPDATE cases SET deleted_at = CURRENT_TIMESTAMP WHERE id = ?`. الـ row يَبقى في DB لكنه "tombstoned".

### 5.6 `undelete_case(case_id) -> bool` (line 692+)

`UPDATE cases SET deleted_at = NULL WHERE id = ?`.

### 5.7 `purge_old_deletions(retention_days)` (line 758+)

DELETE الـ rows القديمة `WHERE deleted_at IS NOT NULL AND deleted_at < CURRENT_TIMESTAMP - retention_days`.

---

## 6. Batch Operations

### 6.1 `delete_cases_batch(case_ids: list[int]) -> int` (line 872)

Soft-delete متعدد. يُنفّذ في batches من `SQLITE_BATCH_CHUNK` (من `setting_keys`).

### 6.2 `undelete_cases_batch(case_ids)` (line 977)

Symmetric للـ delete_cases_batch.

### 6.3 `batch_update_field(case_ids, field, value, *, scope=None) -> int` (line 1059)

UPDATE متعدد لنفس field. مفيد لـ "bulk apply" في الـ UI.

---

## 7. Read APIs

### 7.1 `get_all_with_status(*, scope='*', limit=None) -> list[dict]` (line 1309)

الـ workhorse للـ UI:
- JOIN مع `status_types`.
- يُضيف computed fields: `status_name`, `status_color`, `is_monitored`, `days_remaining`, `deadline_status`.
- `scope='*'` = كل workspaces (للـ admin tooling).

### 7.2 `count_cases(*, scope='*', include_deleted=False) -> int` (line 1387)

عدد القضايا، optionally بالتومبستونز.

### 7.3 `get_all_keys(*, scope=None) -> list[dict]` (line 1421)

يُعيد فقط `[{'id': ..., 'mark_text': ..., 'app_no': ..., 'country': ...}, ...]`. مفيد لـ duplicate detection في import.

### 7.4 `get_filtered(filters: dict, *, scope=None, limit=None)` (line 1465)

أعقد read API. يَدعم:
- text search (LIKE أو FTS).
- status filter.
- date range.
- column filters.
- pagination.

### 7.5 `get_distinct_column_values(...)` (line 1849)

للـ filter dropdowns.

---

## 8. Computed Fields في `_build_enriched_cases` (line 1154)

لكل row من DB، يُضيف:
- `status_name`، `status_color`، `is_monitored` (من JOIN).
- `days_remaining` (من `utils.date_utils.days_remaining`).
- `deadline_status` (من `utils.deadline_status.classify` بـ thresholds من `logic.py`).

---

## 9. Notification Operations

### 9.1 `mark_notified(case_id)` (line 2069)
`UPDATE cases SET notified_today=1, last_notified=CURRENT_TIMESTAMP WHERE id=?`.

### 9.2 `mark_notified_batch(case_ids)` (line 2125)
نفس الـ above لكن متعدد. يَستخدم `idx_cases_notify_pending` partial index.

### 9.3 `unmark_notified_batch(case_ids)` (line 2227)
عكس mark — لـ تَراجع manual.

### 9.4 `atomic_reset_notified(today)` (line 2268)

```python
def atomic_reset_notified(today: str) -> None:
    with _cycle_lock:  # serialize مع check cycle
        with write_lock:
            conn.execute(
                'UPDATE cases SET notified_today=0 WHERE notified_today=1'
            )
            conn.commit()
            settings_db.set(SystemKeys.LAST_RESET_DATE, today)
```

Atomic = lock مزدوج (`_cycle_lock` + `write_lock`) + commit واحد.

---

## 10. Lock Ordering

التعليق المُفصَّل في وثائق المشروع: الـ chain هو:

```
write_lock → cases_db._cycle_lock → cases_db._cache_lock → history_db._failure_lock → app_state._lock → database._lock
```

> **هذا الترتيب حرج**: قَلبه = deadlock محتمل.

---

## 11. الاعتمادات على Layers أخرى

- **column_meta_db** (Repository آخر): للـ whitelist + essential mappings.
- **logic** (Business Logic layer): للـ threshold cache.
- **app_state** (Cross-cutting): للـ active scope.
- **write_lock** (Concurrency): لكل write.
- **deadline_status, date_utils** (utilities): للـ computed fields.

---

## 12. ملاحظات على التصميم

### 12.1 cases_db هو "fat repository"

2,404 سطر — يَخلط:
- CRUD primitives.
- Validation (يَجب يَكون في domain layer).
- Computed fields (يَجب يَكون في domain layer).
- OCC logic.
- FTS retry orchestration.

في الفلسفة المعمارية (Lego)، Validation و Computed fields يَنتميان لـ Business Logic layer.

### 12.2 Lazy imports
`from modules import column_meta_db` لتجنب circular imports. شائع في الملف.

### 12.3 fts_retry coverage
كل insert/update/delete مغلَّف بـ `fts_retry`. consistency جيد.

### 12.4 Optimistic Locking ضروري
`version` field في كل row. UI يَأخذ version مع الـ row، يُمَرّره في update. لو DB تَجاوز هذه version، update يَفشل بـ `OptimisticLockError`.

### 12.5 Soft delete بدلاً من hard delete
كل DELETE = `UPDATE deleted_at`. الـ history يُحفَظ. الـ purge يَحدُث لاحقاً.

---

## 13. خلاصة

- `cases_db.py` = أكبر repository (2,404 سطر).
- يُغطّي CRUD + batch + read APIs + notifications + soft-delete.
- يَستخدم whitelist ديناميكي (per scope) من `column_meta_db`.
- `_execute_update` يَستخدم OCC عبر `version` field.
- `atomic_reset_notified` يَستخدم lock مزدوج.
- اعتماد كثيف على Engine (database.py) و على repositories أخرى (column_meta_db).
- يَخلط validation + computed fields مع CRUD = "fat repository".
- 5+ إصلاحات تاريخية موثقة (DB-17, F-21, F-15, F-04, F-08, Batch 01/2.1).
