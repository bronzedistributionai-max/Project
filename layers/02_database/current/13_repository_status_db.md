# 13 — Repository: status_db.py

> **النطاق**: CRUD على `status_types` table — أنواع حالات القضايا (Ongoing، CLOSED، N/A، Registered، ...).
> **الملف**: `modules/status_db.py` — 306 سطر (الأصغر بين main repositories).
> **الـ table**: `status_types (id PK, name UNIQUE COLLATE NOCASE, color_hex, is_monitored, sort_order, created_at)`.

---

## 1. الـ APIs الرئيسية

### 1.1 Read

```python
get_all() -> list[dict]                    # ordered by sort_order
get_by_id(status_id: int) -> dict | None
get_by_name(name: str) -> dict | None      # case-insensitive (LOWER(name)=LOWER(?))
```

### 1.2 Write

```python
add(name, color_hex='#AAAAAA', is_monitored=1, sort_order=99) -> int
update(status_id, name=None, color_hex=None, is_monitored=None, sort_order=None) -> None  # partial
delete(status_id: int) -> None             # FK-protected
insert_defaults() -> None                   # first run
```

---

## 2. Schema

من v14a (مُعاد بناءه):

```sql
CREATE TABLE status_types (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT UNIQUE NOT NULL COLLATE NOCASE,
    color_hex    TEXT DEFAULT '#AAAAAA',
    is_monitored INTEGER DEFAULT 1,
    sort_order   INTEGER DEFAULT 99,
    created_at   DATETIME DEFAULT CURRENT_TIMESTAMP
)
```

`COLLATE NOCASE` يَمنع 'Ongoing' و 'ONGOING' من الوجود معاً.

---

## 3. الـ Defaults (insert_defaults)

```python
defaults = [
    ('Ongoing',    '#2196F3', 1, 1),  # blue, monitored
    ('CLOSED',     '#9E9E9E', 0, 2),  # gray, not monitored
    ('N/A',        '#FF9800', 0, 3),  # orange, not monitored
    ('Registered', '#4CAF50', 0, 4),  # green, not monitored
]
conn.executemany('INSERT OR IGNORE INTO status_types ...', defaults)
```

`is_monitored=1` لـ Ongoing فقط — يَعني الإشعارات تُرسَل لـ cases بهذه الحالة.

---

## 4. `_publish_statuses_changed()` (line 24)

```python
def _publish_statuses_changed() -> None:
    try:
        from utils import event_bus
        from utils.setting_keys import Events
        event_bus.publish(Events.STATUSES_CHANGED)
    except Exception as exc:
        logger.warning(...)
```

يُستَدعى بعد كل add/update/delete. UI يَستمَع → يُحَدّث dropdowns.

---

## 5. الـ Writes تَأخذ write_lock (Batch 04 / Snake.md 2.5)

كل من add، update، delete يَدخل `with write_lock:`.

> "honour the 'one critical section' invariant — all writers take write_lock. RLock is reentrant."

---

## 6. `delete(status_id)` — FK-protected (Patch 1, #20)

التدفق:

```python
with write_lock:
    conn.execute('BEGIN IMMEDIATE')
    
    live_count = conn.execute(
        'SELECT COUNT(*) FROM cases WHERE status_id = ? AND deleted_at IS NULL',
        (status_id,)
    ).fetchone()[0]
    deleted_count = conn.execute(
        'SELECT COUNT(*) FROM cases WHERE status_id = ? AND deleted_at IS NOT NULL',
        (status_id,)
    ).fetchone()[0]
    
    if live_count > 0:
        raise DatabaseError(f'{live_count} live case(s) still use this status. Re-assign first.')
    if deleted_count > 0:
        raise DatabaseError(f'{deleted_count} recently-deleted case(s) ... Retry after 30-day purge.')
    
    conn.execute('DELETE FROM status_types WHERE id = ?', (status_id,))
    conn.commit()
```

### 6.1 Atomicity
`BEGIN IMMEDIATE` يَجعَل الـ count check + delete atomic — يَمنع TOCTOU race بين SELECT COUNT و DELETE.

### 6.2 Split counts (Snake.md 2.15)
يُفَرّق بين live و soft-deleted cases. user يَفهم: live → re-assign manually؛ deleted → wait for purge.

### 6.3 IntegrityError safety net
لو الـ FK constraint trip بطريقة ما (race exotic)، الـ exception handler يُحَوّله إلى `DatabaseError` واضح.

### 6.4 F-014 — rollback on non-IntegrityError
لو exception آخر (disk full، locked)، يَفعَل rollback ليَترك connection نظيف.

---

## 7. `add(name, ...)` — case-insensitive duplicate check

```python
existing = get_by_name(stripped)  # uses LOWER(name) match
if existing:
    raise DatabaseError(f"This status already exists: '{existing['name']}'")
```

ثم INSERT تحت write_lock. لو IntegrityError سَلِّمَت من الـ pre-check race، يُحوَّل إلى DatabaseError.

---

## 8. Lazy imports

```python
from utils.write_lock import write_lock  # داخل الدالة
from utils import event_bus              # داخل _publish
```

لتَجنّب circular imports.

---

## 9. ما لا يَفعَله

- لا cache (الـ table صغير، نادر التغيير).
- لا OCC (لا version field).
- لا soft delete (DELETE الفعلي).
- لا insert via batch إلا في `insert_defaults`.

---

## 10. الخلاصة

- أصغر repository في الـ codebase.
- 4 default statuses عند first run.
- Schema مع `COLLATE NOCASE` يَمنع case-only duplicates.
- delete FK-protected مع split counts (live vs tombstone).
- atomic BEGIN IMMEDIATE في delete لمنع TOCTOU.
- write_lock في كل write.
- يُنشَر `STATUSES_CHANGED` event بعد كل mutation.
- F-014، Patch 1/#20، Snake.md 2.15 = إصلاحات تاريخية.
