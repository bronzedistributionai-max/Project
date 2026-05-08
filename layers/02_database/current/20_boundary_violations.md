# 20 — Boundary Violations (كسور الحدود)

> **النطاق**: أين تَتجاوز الـ Database layer حدودها؟ أين تَتجاوزها طبقات أخرى؟
> **المرجع**: `IDEA.md` و `00_INITIAL_LAYER_MAP.md` (المسؤوليات + ما لا تفعله).

---

## 1. مَنهجية الفحص

كسر حدود = اعتماد لا يَتطابق مع المسؤولية المعلنة. أسأل لكل dependency:
- هل هذا الاعتماد ضمن الـ "مسؤولية" المعلنة؟
- هل الاتجاه صحيح (high → low، أم low → high)؟

---

## 2. كسور حدود من Database **خارجاً**

### 2.1 Database → Configuration (Engine يَقرأ app_config في كل اتصال جديد)

**الموقع**: `modules/database.py:631-637`

```python
try:
    from utils import app_config as _ac
    _wal_size_cap = int(_ac.get("db_wal_size_limit_bytes", 67_108_864))
    _wal_autocp_pages = int(_ac.get("db_wal_autocheckpoint_pages", 200))
except Exception:
    _wal_size_cap = 67_108_864
    _wal_autocp_pages = 200
```

**الكسر**: Engine يُلَوِّث نفسه بـ knowledge عن الـ Config layer.

**الأثر**: لو Configuration تَتغيَّر (rename keys، schema)، Engine يَنكسر.

**التخفيف**: defaults آمنة لو app_config غير متاح.

---

### 2.2 Database → settings_db (Engine يَقرأ من Repository!)

**الموقع**: `modules/database.py:209-213` (`_resolve_connection_timeout`)

```python
from modules import settings_db
key = 'DB_MAIN_THREAD_TIMEOUT' if is_main else 'DB_BACKGROUND_TIMEOUT'
raw = settings_db.get_int(key, default=default)
```

**الكسر**: Engine (L3 conceptually) يَستهلك Repository (L4) — اتجاه معكوس.

**الأثر**: دائرة استيراد محتملة. تُحَلّ بـ:
- lazy import (داخل الدالة).
- re-entrancy guard (`_local.resolving_timeout`) — F-001 fix.

> هذا الكسر تاريخي وموثق. لكنه مكسور معمارياً.

---

### 2.3 Database → event_bus (Engine يَنشُر events)

**الموقع**: `modules/database.py:794-803` (`close_all`), `database.py:3366-3373` (`fts_retry`)

```python
from utils import event_bus
from utils.setting_keys import Events
event_bus.publish(Events.DB_HEALTH_DEGRADED, {...})
```

**الكسر**: Engine يَعرف عن الـ event_bus (Cross-cutting / Logging & Diagnostics).

**الأثر**: مقبول معمارياً — observability cross-cutting. لكنه قد يَفشل لو event_bus غير متاح (lazy import محمي بـ try/except).

---

## 3. كسور حدود من **خارج** Database **داخلاً**

### 3.1 logic.py → cases_db, settings_db (Domain → Repository)

**الموقع**: `modules/logic.py:42` (تقريبي)

```python
from modules import cases_db, settings_db
```

**الكسر**: Domain Logic يَجب أن يَكون pure — لا يَعرف عن Persistence.

**الأثر**:
- cannot test logic in isolation (يَلزم DB).
- changes to schema تَكسر logic.

**موثَّق في**: 11 (`cases_db`).

---

### 3.2 ui/redesign/main_window.py → cases_db, history_db, file_manager, column_meta_db

**الموقع**: `ui/redesign/main_window.py:42`

```python
from modules import cases_db, history_db, file_manager, column_meta_db
```

**الكسر**: UI يَعرف عن Repositories مباشرة، يَتجاوز Application Services.

**الأثر**:
- استبدال UI = إعادة كتابة كل DB calls.
- لا abstraction للـ business operations.

**موثَّق في**: 19.

---

### 3.3 ui/redesign/* (كل ملفات UI redesign) → Repos

**الملفات**:
- `import_window.py` → cases_db, column_meta_db, mapping_db
- `import_issue_inspector.py` → cases_db, column_meta_db
- `table_widget.py` → cases_db, column_meta_db

**نفس الـ pattern**.

---

### 3.4 ui/* (top-level) → Repos

- `common_actions.py` → cases_db, history_db.
- `settings_window.py` → settings_db, status_db, column_meta_db.

**كسر مماثل**.

---

### 3.5 column_meta_db → database (ALTER TABLE!)

**الموقع**: `modules/column_meta_db.add_column`

```python
conn.execute(f'ALTER TABLE cases ADD COLUMN "{column_name}" {sql_type}')
```

**الكسر**: Repository يُغَيِّر schema.

**الأثر**:
- migrations الـ formal (في `database.py:initialize`) لا تَعرف عن هذه الأعمدة.
- `CURRENT_SCHEMA_VERSION` لا يَزيد.
- لو user يَنقل DB إلى machine جديد، الأعمدة الديناميكية تَنتقل، لكن الـ logic لا يَعرف عنها بدون column_meta.

**التخفيف**: column_meta هو single source of truth، يَنتقل مع DB.

---

### 3.6 Engine يَدير write_lock contract لكن write_lock في طبقة منفصلة

**الموقع**: `utils/write_lock.py` (طبقة Cross-cutting / لكن جزء من DB layer wide).

**الكسر**: الـ write_lock يَفترِض اتفاق ضمني مع كل من يَكتب على DB. لكنه يَعيش في `utils/`.

**الأثر**: لو developer جديد لم يَقرأ contract، يَكتب write بدون lock → lost updates.

---

## 4. كسور التَسرّب الـ Internal (Database داخل نفسها)

### 4.1 cases_db يَخلط CRUD + Validation + Computed Fields

**الموقع**: `modules/cases_db.py`

- `_validate_case_fields` — يَجب أن يَكون في Domain Logic.
- `_normalize_deadline_fields` — يَجب أن يَكون في Domain Logic.
- `_build_enriched_cases` (computed days_remaining، deadline_status) — يَجب أن يَكون في Domain Logic.

**الكسر**: Repository يَطبّق business rules.

---

### 4.2 import_writer يَتجاوز cases_db.insert_case

**الموقع**: `modules/import_writer.py`

يَكتب مباشرة على `cases` عبر `get_connection()`، يَتجاوز Repository.

**الأثر**:
- duplicates الـ validation logic.
- لو cases_db.insert_case تَتغير، import_writer قد لا يُحَدّث.

---

### 4.3 history_db يَستخدم ContextVars المُعَيَّنة من server/rpc_app

**الموقع**: `modules/history_db.py:25` + `server/rpc_app.py middleware`

```python
# في history_db
current_user: ContextVar[str] = ContextVar('current_user', default='User')

# في rpc_app middleware
current_user.set(request.headers.get('X-Caller-User', 'User'))
```

**الكسر**: Repository يَعتمد على Communication layer لتَعيين الـ context.

**الأثر**: لو يَستدعي history_db.log من غير-RPC path، الـ default 'User' يُستَخدَم بصمت.

---

## 5. الـ Lock Chain يَمتد عبر طبقات

الـ canonical lock order:

```
write_lock                       (← Cross-cutting / utils)
  → cases_db._cycle_lock         (← Repository)
  → cases_db._cache_lock         (← Repository)
  → history_db._failure_lock     (← Repository)
  → app_state._lock              (← Cross-cutting / utils)
  → database._lock               (← Engine)
```

**الكسر**: lock chain يَنبسط عبر utils + modules. الـ ordering مُعتَمَد عبر طبقات.

---

## 6. ملخص الكسور

| الكسر | الاتجاه | الخطورة |
|-------|---------|---------|
| Engine → Configuration (app_config) | معكوس | متوسطة |
| Engine → Repository (settings_db) | معكوس | عالية (دائرة) |
| Engine → Cross-cutting (event_bus) | مَشروع | منخفضة |
| Domain → Repository (logic) | معكوس | عالية |
| UI → Repository (مباشرة) | يَتجاوز Services | عالية |
| Repository → schema (ALTER TABLE) | يَتجاوز migrations | متوسطة |
| Repository يَخلط validation + computed | يَخلط مسؤوليات | عالية |
| import_writer يَتجاوز cases_db | duplication | متوسطة |
| Repository → ContextVar مَعَيَّن من Comm | اعتماد ضمني | متوسطة |

---

## 7. ما الذي يَعمل **بشكل صحيح** (لا كسر)

- repositories تَستهلك Engine عبر `get_connection()` ← اتجاه صحيح.
- main.py يَستهلك Engine للـ lifecycle ← مَشروع.
- server/rpc_app.py يَستهلك Repos كـ communication boundary ← مَشروع.
- write_lock يُستَخدَم من كل writers ← consistency جيد.
- post-write hooks في settings_db تَنتشر عبر event_bus ← clean integration.

---

## 8. الخلاصة

- 9+ كسور حدود مُكتَشَفة، 4 منها عالية الخطورة.
- 3 كسور من Database خارجاً (Engine يَعرف عن طبقات أعلى).
- 5+ كسور من خارج داخلاً (UI يَتجاوز Services).
- كسور داخلية في Database (cases_db يَخلط مسؤوليات).
- الـ lock chain يَمتد عبر طبقات.
- بعض الكسور تاريخية موثَّقة (F-001 re-entrancy guard).
- بعض الكسور هيكلية تَحتاج إعادة تنظيم (UI → Services → Repos).
