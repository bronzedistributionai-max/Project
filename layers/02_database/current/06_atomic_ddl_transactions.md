# 06 — Atomic DDL Transactions

> **النطاق**: كيف نَضمَن أن migration table-rebuild يَكون atomic (كله أو لا شيء)؟
> **الملف**: `modules/database.py`.
> **الدالة**: `atomic_ddl_transaction(conn, *, foreign_keys_off=False)` — context manager.
> **Marker**: F-16.

---

## 1. المشكلة التي تُحلّها هذه الدالة

### 1.1 السلوك الافتراضي في Python sqlite3

`sqlite3` Python module يَستخدم `isolation_level=""` افتراضياً. هذا يعني:
- يَفتح transaction ضمنياً قبل أول DML statement.
- **يُصدر `COMMIT` ضمنياً قبل أي DDL statement** (CREATE TABLE, ALTER TABLE, DROP TABLE).

التداعيات:
```python
# هذا الكود ليس atomic كما يبدو
conn.execute('ALTER TABLE foo RENAME TO _foo_old')   # Python يُصدر COMMIT قبلها
conn.execute('CREATE TABLE foo (...)')                # Python يُصدر COMMIT قبلها
conn.execute('INSERT INTO foo SELECT ... FROM _foo_old')  # خارج أي transaction
conn.execute('DROP TABLE _foo_old')                   # COMMIT آخر
```

لو فشل أي step (مثلاً `INSERT`)، الـ steps السابقة (RENAME) **لا تَتراجع**. النتيجة: `_foo_old` موجود لكن `foo` فارغ — DB في حالة كسر.

### 1.2 الحل: `isolation_level = None`

`isolation_level = None` (autocommit حقيقي) يعني Python يَمرّر SQL مباشرة إلى SQLite بدون تعديل. SQLite **يَدعم transactional DDL** — `CREATE`, `DROP`, `ALTER` كلها قابلة للـ rollback داخل transaction صريح.

---

## 2. التنفيذ (database.py:276-373)

```python
@contextmanager
def atomic_ddl_transaction(conn: '_ConnectionWrapper', *,
                           foreign_keys_off: bool = False):
    raw = object.__getattribute__(conn, '_conn')
    old_isolation = raw.isolation_level
    try:
        try:
            raw.commit()  # Flush any pending implicit transaction
        except Exception:
            pass

        raw.isolation_level = None  # True autocommit

        if foreign_keys_off:
            raw.execute('PRAGMA foreign_keys = OFF')
            raw.execute('PRAGMA legacy_alter_table = ON')

        raw.execute('BEGIN IMMEDIATE')
        yield conn
        raw.execute('COMMIT')
    except BaseException:
        try:
            raw.execute('ROLLBACK')
        except Exception:
            pass
        raise
    finally:
        if foreign_keys_off:
            try:
                raw.execute('PRAGMA legacy_alter_table = OFF')
            except Exception as _la_exc:
                logger.debug('atomic_ddl_transaction: legacy_alter_table OFF failed: %s', _la_exc)
            try:
                raw.execute('PRAGMA foreign_keys = ON')
            except Exception as _fk_exc:
                # Issue 004: mark connection tainted
                logger.error('atomic_ddl_transaction: could not restore PRAGMA foreign_keys = ON ...')
                object.__setattr__(conn, '_tainted', True)
        raw.isolation_level = old_isolation
```

---

## 3. التدفق المنطقي

### 3.1 Setup phase
1. **استرجع `raw` connection** (الـ `sqlite3.Connection` الحقيقية، ليس الـ wrapper).
2. **احفظ `old_isolation`** لاستعادتها لاحقاً.
3. **Flush pending transaction**: `raw.commit()` — لو هناك transaction ضمنية مفتوحة، اقفلها قبل تغيير المود.
4. **Switch to autocommit**: `raw.isolation_level = None`.
5. **(اختيارياً) Disable FK**: لو `foreign_keys_off=True`:
   - `PRAGMA foreign_keys = OFF` — يُعطّل FK enforcement.
   - `PRAGMA legacy_alter_table = ON` — يَمنع `ALTER TABLE RENAME` من تحديث FK references في child tables.
6. **Begin transaction**: `raw.execute('BEGIN IMMEDIATE')` — يَأخذ write lock فوراً، يَمنع writers آخرين.

### 3.2 Yield phase
```python
yield conn
```
الـ caller يُنفّذ DDL داخل الـ context.

### 3.3 Commit phase
```python
raw.execute('COMMIT')
```
كل تغييرات الـ DDL تُكتَب atomically.

### 3.4 Exception path
```python
except BaseException:
    raw.execute('ROLLBACK')
    raise
```
أي exception → ROLLBACK → re-raise.

> **ملاحظة**: `BaseException` (لا `Exception`) — يَلتقط حتى `KeyboardInterrupt` و `SystemExit`. لذا لو user ضغط Ctrl+C في منتصف migration، الـ DDL يُتراجَع.

### 3.5 Cleanup phase (`finally`)
```python
finally:
    if foreign_keys_off:
        # Restore PRAGMAs
        raw.execute('PRAGMA legacy_alter_table = OFF')
        raw.execute('PRAGMA foreign_keys = ON')  # ← critical
    raw.isolation_level = old_isolation
```

**نقطة حرجة (Issue 004 FIX)**: لو `PRAGMA foreign_keys = ON` فشل (نادر جداً، لكن ممكن في حالات connection state تالف):
- الاتصال يَبقى مع FK=OFF.
- INSERTs مستقبلية قد تخلق orphan rows صامتة.
- الحل: نُعلِّم الـ wrapper `_tainted = True`.
- الـ `get_connection()` التالي يَستبدل الاتصال (انظر تقرير 02 §3.3).

---

## 4. متى نستخدم `foreign_keys_off=True`

عند:
- **Table rename + drop**: لو نُسمّي `cases` → `_cases_old` ثم `DROP _cases_old`، أي FK في child tables (مثل `notification_log.case_id`) سيكون مكسوراً.
- **Schema rebuild**: عند rebuild كامل لجدول مع FK references.

أمثلة في الـ migrations:
- **v9**: `cases` redesign — لكن لم يُستخدم `foreign_keys_off` (?)
- **v11**: rebuild cases بدون NOT NULL على mark_text — `foreign_keys_off=True`.
- **v14a**: rebuild status_types مع COLLATE NOCASE — `foreign_keys_off=True`.

---

## 5. لماذا `BEGIN IMMEDIATE` لا `BEGIN`?

`BEGIN` (deferred) يَنتظر حتى أول write لأخذ الـ write lock. هذا يَفتح race window:
- Process A: BEGIN deferred.
- Process B: BEGIN deferred.
- Process A: writes — gets write lock.
- Process B: writes — `OperationalError: database is locked`.

`BEGIN IMMEDIATE` يَأخذ الـ write lock **فوراً**. لو متاح → نَستمر. لو لا → يَفشل فوراً (لا مفاجآت لاحقة).

---

## 6. أنماط الاستخدام في الـ Migrations

### 6.1 Simple wrap (v9 partial)
```python
with atomic_ddl_transaction(conn):
    conn.execute('DROP TRIGGER IF EXISTS cases_fts_ai')
    conn.execute('DROP TABLE IF EXISTS cases_fts')
    # ...
```

### 6.2 With FK off (v11)
```python
with atomic_ddl_transaction(conn, foreign_keys_off=True):
    conn.execute(f'CREATE TABLE cases_v11_tmp (...)')
    conn.execute(f'INSERT INTO cases_v11_tmp SELECT ... FROM cases')
    conn.execute('DROP TABLE cases')
    conn.execute('ALTER TABLE cases_v11_tmp RENAME TO cases')
```

### 6.3 Multiple atomic transactions in same migration (v14)
```python
# v14a — status_types
with atomic_ddl_transaction(conn, foreign_keys_off=True):
    conn.execute('ALTER TABLE status_types RENAME TO _status_types_old')
    # ...

# v14b — history_log index (separate atomic block)
with atomic_ddl_transaction(conn):
    conn.execute('DROP INDEX IF EXISTS idx_history_case')
    conn.execute('CREATE INDEX idx_history_case_date ...')
```

كل block atomic بمفرده. لو v14a نجح و v14b فشل، الـ DB في حالة وسط (status_types جديد، history_log indexes ناقصة) — هذا مقبول لأن next startup يطبّق v14b من جديد.

---

## 7. ما لا تَفعَله `atomic_ddl_transaction`

### 7.1 لا تَتعامل مع write_lock
الـ context manager لا يَأخذ `utils.write_lock`. الـ caller (الـ migration block في `initialize`) يَفتَرض أن startup phase = single threaded → لا حاجة لـ write_lock.

> **خطر محتمل**: لو شيء `else` يحاول الكتابة بالتوازي مع migration، sqlite سيَرفع `database is locked`. في الواقع، startup serial → غير ممكن.

### 7.2 لا تَتعامل مع savepoints
SQLite يَدعم SAVEPOINTs (nested transactions). الكود لا يَستخدمها. لو migration block فيه nested logic، يَجب يَكون كله في transaction واحدة.

### 7.3 لا تُتعامل مع transactions المفتوحة سابقاً
الـ `raw.commit()` في البداية يُحاول flush. لو فشل (transaction مكسورة)، الـ exception يُلتَقط ويُهمَل (`pass`). هذا قد يَخفي مشكلة.

---

## 8. ملاحظات على التصميم

### 8.1 استخدام `object.__getattribute__(conn, '_conn')`
لاستخراج الـ raw connection بدون التشويش بـ `__getattr__`. السبب: الـ wrapper's `__getattr__` يُمَرِّر إلى `_conn`، لكن للوصول إلى `_conn` مباشرة، يَجب bypass الـ `__getattr__` (الذي قد يكسر الـ recursion).

### 8.2 الـ `isolation_level=None` كلوبال للـ connection
بعد `with atomic_ddl_transaction(...):`, الـ `isolation_level` يُستَعاد. لكن داخل الـ context، الـ connection بكامله في autocommit mode. لو thread آخر يَستخدم نفس الـ connection (مستحيل بـ thread-local، لكن نظرياً)، سيَرى autocommit.

### 8.3 الـ tainted flag = حماية ذكية
بدلاً من crash أو silent corruption، الـ tainted flag يَنقل المشكلة للـ `get_connection` لاستبدال الاتصال. هذا تصميم defensive ممتاز.

### 8.4 لا توجد timeout
الـ `BEGIN IMMEDIATE` يَأخذ write lock أو يَفشل فوراً. لا انتظار. هذا قد يَجعَل migration حساس لـ contention.

---

## 9. الخلاصة

- `atomic_ddl_transaction` يَحلّ مشكلة Python sqlite3 الذي يُصدر COMMIT ضمنياً قبل DDL.
- يَستخدم `isolation_level = None` + `BEGIN IMMEDIATE` يدوي.
- يَدعم اختيارياً تعطيل FK enforcement (للـ table renames).
- يَلتقط `BaseException` (حتى Ctrl+C) ويَتراجع.
- يَتعامل مع PRAGMA restoration failures عبر tainted flag.
- يُستَخدَم في migrations v9, v11, v14a, v14b, v17 (table rebuilds).
- لا يَتعامل مع write_lock (يَفتَرض startup single-threaded).
