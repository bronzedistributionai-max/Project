# 08 — Full-Text Search (FTS5)

> **النطاق**: كيف يُدعَم البحث النصي السريع؟ كيف نَتعامل مع SQLite builds التي تَفتقر FTS5؟
> **الملف**: `modules/database.py`.
> **الدوال**: `is_fts_available`, `is_fts_error`, `fts_retry`, `rebuild_fts_index`, `rebuild_fts_triggers`.

---

## 1. لماذا FTS5؟

البحث في `cases.mark_text` كان يَستخدم `LIKE '%query%'` — full table scan على كل query، يصبح بطيئاً تجاوز ~10k row.

FTS5 = SQLite extension للبحث النصي السريع. مع `tokenize='trigram'`:
- يَدعم البحث substring بدون wildcards.
- يَستخدم indexed inverted lookup → سريع حتى مع 100k+ row.
- يدعم phrases و boolean queries (لكن المشروع يَستخدم substring فقط).

---

## 2. الجدول `cases_fts`

```sql
CREATE VIRTUAL TABLE cases_fts USING fts5(
    mark_text, app_no, owner_name,
    tokenize='trigram'
)
```

- **Virtual table**: ليست جدول SQLite عادي، بل interface لـ FTS5 module.
- **3 أعمدة فقط**: `mark_text`, `app_no`, `owner_name` (الأكثر بحثاً).
- **trigram tokenizer**: يَكسر النص إلى trigrams (3-char) لكل واحد. يَدعم substring search ("ابن" يَجد "اِبني").

### 2.1 المزامنة مع `cases`

3 triggers تَحفظ `cases_fts` متزامناً:
- `cases_fts_ai` (after insert)
- `cases_fts_ad` (after delete)
- `cases_fts_au` (after update)

هذه تُعاد بناؤها بـ `rebuild_fts_triggers()` عند تغيير الأعمدة الديناميكية.

---

## 3. `_fts_available: bool` (database.py:273)

Flag مُعَيَّن في `initialize()` بناءً على وجود `cases_fts` في `sqlite_master`.

```python
def is_fts_available() -> bool:
    return _fts_available
```

### 3.1 السبب

ليس كل SQLite build يَدعم FTS5 trigram tokenizer. خاصة:
- بعض إصدارات Windows OS-bundled SQLite.
- بعض distros Linux قديمة.
- PyInstaller frozen builds تَستخدم SQLite الـ Python bundled (يَدعم FTS5 عادةً).

لو الـ trigram tokenizer غير متوفر:
- Migration v6 يَفشل بـ exception.
- الكود يَلتقط الـ exception ويُسجِّل warning.
- `_fts_available` يَبقى `False`.
- البحث يَعود إلى LIKE fallback.

---

## 4. `is_fts_error(exc: Exception) -> bool` (database.py:3300-3315)

تَستخدم heuristic لتحديد لو الـ exception من FTS:

```python
def is_fts_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    if 'fts5' in msg or 'fts_content' in msg or 'cases_fts' in msg:
        return True
    if _fts_available and 'sql logic error' in msg:
        if any(t in msg for t in ('cases_fts', 'cases_fts_ai', 'cases_fts_ad', 'cases_fts_au')):
            return True
    return False
```

### 4.1 المنطق

1. صريح: `'fts5'` أو `'fts_content'` أو `'cases_fts'` في الـ message.
2. ضمني: `'sql logic error'` + ذكر trigger name → غالباً FTS issue.

### 4.2 الاستخدام

في `fts_retry()` لتقرير: هل نَستحق إعادة المحاولة بعد rebuild؟ أم exception آخر يَجب propagate.

---

## 5. `fts_retry(operation, conn, context, ...)` (database.py:3318-3374)

نمط استرداد مركَّب: **try → fail → rollback → rebuild → retry once**.

### 5.1 المنطق

```python
def fts_retry(operation, conn, context, *, on_rollback=None, max_retries=1):
    attempts = 0
    while True:
        try:
            return operation()
        except sqlite3.OperationalError as exc:
            conn.rollback()
            if on_rollback:
                on_rollback()
            if not is_fts_error(exc):
                raise
            attempts += 1
            if attempts > max_retries:
                logger.error(...)
                raise
            logger.warning(...)
            rebuild_fts_index()
            event_bus.publish(Events.DB_HEALTH_DEGRADED, {...})  # F-007
```

### 5.2 السياق

في `cases_db.py` و `import_writer.py`، أي INSERT/UPDATE/DELETE على `cases` قد يُحَفّز FTS trigger يَفشل (مثلاً، بسبب column drift). الـ pattern:

```python
def _do_insert():
    conn.execute('INSERT INTO cases (...) VALUES (...)')
    conn.commit()
fts_retry(_do_insert, conn, context='insert_case')
```

### 5.3 الـ on_rollback callback

اختياري. مفيد لو caller حافظ على state داخلي يَجب يَتراجَع (مثلاً cache invalidation).

### 5.4 CF-01 marker

التعليق `database.py:3322`:
> "Centralizes the FTS5 trigger failure recovery pattern (CF-01) that was previously duplicated across cases_db.py and import_writer.py."

تَوحيد لمنطق كان مكرَّراً.

### 5.5 F-007 audit fix
بعد rebuild، يُنشَر `DB_HEALTH_DEGRADED` event على event_bus → UI تُظهِر warning.

---

## 6. متى يَفشل FTS trigger؟

### 6.1 Column drift
لو الـ trigger كان يَستخدم `mark_text` كَ trademark column، ثم user أعاد تعيين الـ trademark role لـ column آخر (`brand_alias` مثلاً). الـ trigger القديم يَستمر في الإشارة إلى `mark_text` غير الموجود → SQL error.

الـ تجدد عبر `rebuild_fts_triggers()` (يُستَدعى من `column_meta_db` عند تعيين essential role جديد).

### 6.2 Schema mismatch
لو الـ trigger يُحاول INSERT 4 columns لكن `cases_fts` فيها 3 columns فقط → SQL error.

### 6.3 Reserved keyword
لو column name من user يَتعارض مع SQL keyword.

---

## 7. `rebuild_fts_index()` (database.py:3397-3447)

```python
def rebuild_fts_index() -> None:
    if not _fts_available:
        return
    
    mapping = _get_essential_mapping_safe()
    tm_col = _safe_col(mapping.get('trademark_name', 'mark_text'))
    app_col = _safe_col(mapping.get('app_no', 'app_no'))
    
    conn = None
    try:
        conn = get_connection()
        owner_expr = "COALESCE(owner_name,'')" if _has_cases_column(conn, 'owner_name') else "''"
        _has_deleted = _has_cases_column(conn, 'deleted_at')
        where_clause = ' WHERE deleted_at IS NULL' if _has_deleted else ''
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('DELETE FROM cases_fts')
        conn.execute(
            f'INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name) '
            f'SELECT id, COALESCE("{tm_col}",\'\'), '
            f'COALESCE("{app_col}",\'\'), '
            f'{owner_expr} FROM cases{where_clause}'
        )
        conn.commit()
        ...
    except Exception as exc:
        if conn is not None:
            conn.rollback()
        logger.warning('rebuild_fts_index: failed: %s', exc)
```

### 7.1 المنطق

1. لو FTS غير متاح → no-op.
2. اقرأ essential roles لمعرفة أي column = trademark, app_no.
3. اَفتح connection.
4. تحقَّق هل `owner_name` موجود (قد لا يَكون في DBs مخصَّصة).
5. تحقَّق هل `deleted_at` موجود (لـ filter tombstones — DB-01 fix).
6. `BEGIN IMMEDIATE` + DELETE + INSERT SELECT.
7. COMMIT.

### 7.2 BUG-01 FIX
`conn = None` قبل الـ try. لو `get_connection()` نفسها تَفشل (DB locked, shutting down)، الـ except handler لا يَستطيع `conn.rollback()` على conn غير مُعَرَّف → كان يُلَوّن السبب الأصلي بـ `UnboundLocalError`.

### 7.3 DB-01 FIX
استبعاد soft-deleted rows من إعادة بناء FTS. الـ `cases_fts_au` trigger صحيح يَتجاوز tombstones، لكن قبل الـ fix، rebuild_fts_index كان يُعيد إدراجها → search تَرجع ids ثم filtered out بـ outer JOIN — user يَرى rows أقل مما يَدّعي FTS.

---

## 8. `rebuild_fts_triggers()` (database.py:3450-3537)

أكثر تعقيداً من `rebuild_fts_index`. يَهدِم الـ triggers الـ 3 ويُعيد بناءها بأسماء الأعمدة الحالية.

### 8.1 BUG-05 FIX

التعليق في `database.py:3468-3476`:
> "the previous implementation DROPped the 3 triggers first then CREATEd them, each statement in SQLite autocommit mode. If any CREATE failed (bad column mapping, reserved keyword, disk hiccup), the DROPs were already permanent — leaving the DB with NO FTS triggers and silent drift between cases and cases_fts."

الحل: لفّ الـ swap في `atomic_ddl_transaction`.

### 8.2 الـ triggers الـ 3

```sql
-- AFTER INSERT
CREATE TRIGGER cases_fts_ai AFTER INSERT ON cases BEGIN
    INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name)
    VALUES (new.id, COALESCE(new."{tm_col}",''), COALESCE(new."{app_col}",''), {owner_new});
END

-- AFTER DELETE
CREATE TRIGGER cases_fts_ad AFTER DELETE ON cases BEGIN
    DELETE FROM cases_fts WHERE rowid = old.id;
END

-- AFTER UPDATE
CREATE TRIGGER cases_fts_au AFTER UPDATE ON cases BEGIN
    DELETE FROM cases_fts WHERE rowid = old.id;
    INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name)
    SELECT new.id, COALESCE(new."{tm_col}",''), COALESCE(new."{app_col}",''), {owner_new}
    WHERE new.deleted_at IS NULL;
END
```

### 8.3 Batch 02 / Snake.md 2.11

الـ `cases_fts_au` يَفعَل `WHERE new.deleted_at IS NULL` — لو user يَفعل soft-delete (UPDATE deleted_at = timestamp)، الـ row يُسقَط من FTS.

عند undelete (UPDATE deleted_at = NULL)، الـ row يُعاد إدراجه.

---

## 9. هيكل الاستدعاء العام

```
البدء:
  initialize() v6 → CREATE VIRTUAL TABLE cases_fts + 3 triggers
  initialize() v9 → DROP + RECREATE FTS (cases redesign)
  initialize() v11 → DROP + RECREATE triggers (cases rebuild)
  
أثناء التشغيل:
  cases_db.insert_case → fts_retry(...) → trigger cases_fts_ai
  cases_db.update_case → fts_retry(...) → trigger cases_fts_au
  cases_db.delete_case → fts_retry(...) → trigger cases_fts_ad
  
عند تغيير essential role:
  column_meta_db.set_essential_role → rebuild_fts_triggers()
                                    → rebuild_fts_index()
                                    
بعد import كبير:
  rebuild_fts_index() (manual)
```

---

## 10. خلاصة

- FTS5 trigram للبحث substring السريع على `mark_text`, `app_no`, `owner_name`.
- يُتَزامن تلقائياً مع `cases` عبر 3 triggers.
- `_fts_available` flag لرصد builds لا تَدعم trigram → fallback إلى LIKE.
- `is_fts_error` heuristic لتمييز FTS exceptions.
- `fts_retry` pattern: rollback → rebuild → retry once.
- `rebuild_fts_index` يَستثني tombstones (DB-01).
- `rebuild_fts_triggers` atomic (BUG-05).
- 3 إصلاحات تاريخية رئيسية (BUG-01, BUG-05, DB-01).
- الـ triggers ديناميكية — تُعاد بناؤها عند تغيير essential role.
