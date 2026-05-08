# 09 — Rebuild Operations (الفهارس الديناميكية + التحسين)

> **النطاق**: عمليات إعادة بناء الفهارس والـ triggers لمواكبة الأعمدة الديناميكية + تحسين الـ DB.
> **الملف**: `modules/database.py`.
> **الدوال**: `rebuild_unique_index`, `_rebuild_deadline_index`, `_rebuild_composite_status_deadline_index`, `rebuild_dynamic_indexes`, `optimize_database`.

---

## 1. لماذا "rebuild"؟

النظام يَدعم **dynamic columns** عبر `column_meta`:
- user يُمكنه تعيين أي column كـ `trademark_name` role.
- user يُمكنه إنشاء columns جديدة (ALTER TABLE ADD COLUMN).
- user يُمكنه تغيير essential roles (مثلاً `mark_text` → `brand_alias`).

عند التغيير، الفهارس و triggers تَحتاج أن تُعكِس الـ columns الفعلية المستخدَمة.

---

## 2. `_get_essential_mapping_safe()` (database.py:3377-3388)

```python
def _get_essential_mapping_safe() -> dict[str, str]:
    try:
        from modules import column_meta_db
        return column_meta_db.get_essential_mapping()
    except Exception:
        logger.debug('_get_essential_mapping_safe: column_meta_db unavailable', exc_info=True)
        return {}
```

- يَقرأ من `column_meta_db.get_essential_mapping()` — يُعيد `{role: column_name}`.
- لو فشل (column_meta_db غير جاهز خلال early init) → ارجع `{}`.

### 2.1 الـ defaults

```python
tm_col = _safe_col(mapping.get('trademark_name', 'mark_text'))
app_col = _safe_col(mapping.get('app_no', 'app_no'))
country_col = _safe_col(mapping.get('country', 'country'))
dl_col = _safe_col(mapping.get('deadline', 'exp_date'))
```

لو الـ role غير معيَّن، يَستخدم اسم column قياسي (legacy default).

### 2.2 `_safe_col` validation
كل column name يُمَرّر عبر `_safe_col` regex:

```python
_SAFE_COL_RE = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_]*$')

def _safe_col(name: str) -> str:
    if not _SAFE_COL_RE.match(name):
        raise RuntimeError(f'Unsafe column name from column_meta: {name!r}')
    return name
```

defense-in-depth ضد SQL injection لو `column_meta` تالف أو fallback عبر malicious source.

---

## 3. `rebuild_unique_index()` (database.py:3540-3627)

يُعيد بناء `idx_cases_unique` ليَستخدم الـ columns التي تَخدِم roles `trademark_name`, `app_no`, `country` حالياً.

### 3.1 الـ SQL النهائي

```sql
CREATE UNIQUE INDEX idx_cases_unique
ON cases(scope,
         NULLIF(LOWER(TRIM("{tm_col}")), ''),
         NULLIF(LOWER(TRIM("{app_col}")), ''),
         NULLIF(LOWER(TRIM("{country_col}")), ''))
WHERE deleted_at IS NULL
```

### 3.2 ميّزات الـ SQL

- **`scope`** كـ first key (v16+): يَسمَح بنفس mark/app/country في scope مختلفة.
- **`NULLIF(...,'')`**: تَحوّل empty string إلى NULL. SQLite يَعتبر كل NULL مختلف → row مع empty essential field يُعتبر فريد بنفسه (matches import_validator._make_key).
- **`LOWER(TRIM(...))`**: case-insensitive + whitespace-insensitive.
- **`WHERE deleted_at IS NULL`** (partial — Batch 02): يَتجاهل tombstones، يَسمَح بإعادة إنشاء mark بعد soft-delete.

### 3.3 F-002 protection: temp index swap

```python
with atomic_ddl_transaction(conn):
    conn.execute('DROP INDEX IF EXISTS idx_cases_unique_tmp')
    conn.execute(_build_index_sql('idx_cases_unique_tmp'))    # ← قد يَفشل بـ IntegrityError
    conn.execute('DROP INDEX IF EXISTS idx_cases_unique')
    conn.execute('DROP INDEX idx_cases_unique_tmp')
    conn.execute(_build_index_sql('idx_cases_unique'))
```

التسلسل:
1. أَنشئ `idx_cases_unique_tmp` بالشكل الجديد. لو duplicates موجودة → `IntegrityError` → الـ atomic transaction يَتراجَع → الـ index الحيّ يَبقى سليم.
2. لو نَجح: drop الحيّ، drop الـ temp، أَنشئ الجديد بالاسم النهائي.

> **F-002 fix**: قبل هذا، الـ DROP+CREATE swap كان مفصول، crash بينهما = DB بدون unique protection.

### 3.4 Backward compatibility

```python
_has_scope = ... 'scope' in cases columns
_has_deleted_at = ... 'deleted_at' in cases columns
```

لو DB قديم لا يَملك scope أو deleted_at، الـ index يُبنى بشكل أبسط.

---

## 4. `_rebuild_deadline_index()` (database.py:3630-3645)

```python
def _rebuild_deadline_index() -> None:
    mapping = _get_essential_mapping_safe()
    dl_col = _safe_col(mapping.get('deadline', 'exp_date'))
    try:
        conn = get_connection()
        conn.execute('DROP INDEX IF EXISTS idx_exp_date')
        conn.execute(f'CREATE INDEX idx_exp_date ON cases("{dl_col}")')
        conn.commit()
        ...
```

- اسم الـ index ثابت `idx_exp_date` لكنه يُغطّي column ديناميكي.
- بسيط — DROP + CREATE.
- لا atomic_ddl_transaction (مقبول لأن الـ index ليس uniqueness — DROP+CREATE failure ضارّ بالأداء فقط، ليس بالـ correctness).

---

## 5. `_rebuild_composite_status_deadline_index()` (database.py:3648-3661)

```python
conn.execute('DROP INDEX IF EXISTS idx_cases_status_deadline')
conn.execute(f'CREATE INDEX idx_cases_status_deadline ON cases(status_id, "{dl_col}")')
```

Composite index على `(status_id, deadline_col)` — يُسرّع queries مثل:
```sql
SELECT * FROM cases WHERE status_id = ? ORDER BY exp_date
```

---

## 6. `rebuild_dynamic_indexes()` (database.py:3664-3680) — الـ Master

```python
def rebuild_dynamic_indexes() -> None:
    try:
        from modules import column_meta_db
        column_meta_db._invalidate_cache()
    except Exception:
        pass
    rebuild_unique_index()
    rebuild_fts_triggers()
    _rebuild_deadline_index()
    _rebuild_composite_status_deadline_index()
```

- يُستَدعى عند تغيير essential role assignments.
- يُلغي cache في `column_meta_db` للحصول على بيانات حديثة.
- 4 عمليات rebuild متتالية.

### 6.1 الترتيب مهم؟

نظرياً، الترتيب لا يَفرض dependency بين الـ rebuilds (كل واحد مستقل عن الآخر). لكن:
- `rebuild_fts_triggers` تَستدعي `rebuild_fts_index` داخلياً.
- لو unique index فشل (duplicates)، الـ FTS rebuild ما زال يُمَرّ.

---

## 7. `optimize_database()` (database.py:3683-3700)

```python
def optimize_database() -> None:
    try:
        conn = get_connection()
        conn.execute('PRAGMA optimize')
        logger.info('optimize_database: PRAGMA optimize completed')
    except Exception as exc:
        ...
```

### 7.1 ماذا يَفعل `PRAGMA optimize`?

- يُحَلِّل table statistics (ANALYZE).
- يُحدّثها فقط لو مفيد (statistics قديمة).
- يَستفيد منه query planner لاختيار أفضل index.

### 7.2 متى يُستَدعى؟

التعليق في `database.py:3691`:
> "Called from scheduler.py on a weekly basis."

`optimize_database` ليس crucial — `PRAGMA optimize` no-ops لو statistics حديثة.

### 7.3 لاحظ: VACUUM غير مذكور!

التعليق في `database.py:3686-3687`:
> "VACUUM reclaims space from deleted rows (import → delete cycles cause monotonic file growth without it)."

لكن الـ implementation الحالية تَفعَل فقط `PRAGMA optimize`، **ليس VACUUM**. الكود قد يَكون يَنوي إضافة VACUUM لاحقاً، أو الـ comment غير دقيق.

---

## 8. ملاحظات على التصميم

### 8.1 Defense-in-depth ضد SQL injection
كل column name يَمر بـ `_safe_col`. حتى لو `column_meta` تَلوّث (DPAPI failure مثلاً)، الـ regex يَرفض.

### 8.2 Graceful fallback للـ defaults
لو essential mapping فارغ، الكود يَستخدم legacy defaults. لا crash.

### 8.3 atomic_ddl_transaction للـ unique index فقط
الـ unique index هو الوحيد المهم للـ correctness. الـ deadline + composite indexes هي للأداء — لو فشل DROP+CREATE، الـ DB ما زال صحيح، فقط أبطأ.

### 8.4 لا تَتعامل مع write_lock
الـ rebuild operations تَستَخدم connection عادية. الـ caller (مثلاً `column_meta_db.set_essential_role`) يَجب يَأخذ write_lock أولاً.

### 8.5 `BUG-01` و `F-002` و `BUG-05` و `DB-01`
كل هذه أُصلحت تاريخياً — يدلّ على أن الـ rebuild operations كانت مصدراً للـ bugs الحرجة.

---

## 9. خلاصة

- 4 rebuild operations: unique index، FTS triggers، deadline index، composite status_deadline index.
- `rebuild_dynamic_indexes()` يُجمّعها في master function.
- يُستَدعى عند تغيير essential roles (مع invalidation للـ column_meta cache).
- `_safe_col` validation defense-in-depth.
- `atomic_ddl_transaction` للـ unique index swap (F-002).
- `optimize_database()` بسيط — يَدعو `PRAGMA optimize` فقط، رغم أن comment يذكر VACUUM.
- الـ rebuilds الأخرى أبسط — DROP + CREATE بدون atomic guard (OK لأنها performance indexes).
- 4 إصلاحات تاريخية موثقة.
