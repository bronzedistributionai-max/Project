# 19 — Consumers من خارج `modules/` (server/ + ui/ + main)

> **النطاق**: من يَستهلك Database layer من خارج modules/؟
> **المنهج**: Grep على imports + قراءة الكود.

---

## 1. الـ Consumers المُكتَشَفة

| الملف | الطبقة | الاستهلاك |
|------|--------|-----------|
| `main.py` | Lifecycle | `initialize`, `close_all`, `check_recovery_needed`, `restore_from_backup`, `cases_db.atomic_reset_notified`, `settings_db.get`, write_lock |
| `server/rpc_app.py` | Communication | كل الـ Repos + write_lock — RPC dispatcher |
| `server/launcher.py` | Communication | write_lock (drain on shutdown) |
| `ui/redesign/main_window.py` | UI | **`cases_db`, `history_db`, `file_manager`, `column_meta_db`** ← كسر حدود |
| `ui/redesign/import_window.py` | UI | `cases_db`, `column_meta_db`, `mapping_db` |
| `ui/redesign/import_issue_inspector.py` | UI | `cases_db`, `column_meta_db` |
| `ui/redesign/table_widget.py` | UI | `cases_db`, `column_meta_db` |
| `ui/common_actions.py` | UI | `cases_db`, `history_db` |
| `ui/settings_window.py` | UI | `settings_db`, `status_db`, `column_meta_db` |
| `ui/first_run_dialog.py` | UI | `database` (initialize) |

---

## 2. `main.py` (Lifecycle)

استهلاك مَشروع — Lifecycle يَتولى الإقلاع والإيقاف:

```python
# في _setup_database
recovery_info = database.check_recovery_needed()
if recovery_info and recovery_info['needs_recovery']:
    database.restore_from_backup(...)
database.initialize()

# في check_queue
cases_db.atomic_reset_notified(today)

# في _quit_app
database.close_all()
write_lock.try_acquire(timeout=30)  # drain in-flight writes
```

---

## 3. `server/rpc_app.py` (Communication / RPC)

أكبر consumer خارج modules/. لكل API endpoint:

```python
@app.post('/cases')
async def create_case(req: CreateCaseRequest):
    with write_lock:  # serialize all writes
        case_id = cases_db.insert_case(req.fields, scope=req.scope)
    return {'id': case_id}
```

### 3.1 الأنماط

- كل write يَأخذ `write_lock`.
- الـ dispatcher يَستخدم `_dispatch_sync` يَلفّ كل call بـ write_lock + ContextVars (current_user, current_ip).
- كل Repo function تقريباً مُعَرَّضة عبر RPC endpoint.

### 3.2 الـ change-log

```python
_persist_lock = track('rpc_app._persist_lock', reentrant=False)
_changes_lock = threading.Lock()
_changes_cv = threading.Condition(_changes_lock)

def record_change(seq, payload):
    with _persist_lock:
        with _changes_cv:
            # persist + notify long-pollers
```

**Isolated subsystem** — لا يَتداخل مع canonical lock chain.

---

## 4. `server/launcher.py` (Communication)

استهلاك محدود:

```python
# في shutdown(timeout)
from utils.write_lock import write_lock
got = write_lock.acquire(timeout=timeout)  # drain in-flight writes
```

يَتأكد أن لا writes في الطريق قبل uvicorn shutdown.

---

## 5. UI Consumers — كسور حدود

### 5.1 `ui/redesign/main_window.py:42`

```python
from modules import cases_db, history_db, file_manager, column_meta_db
```

UI يَصل إلى Repos مباشرة. **كسر حدود معماري**:
- UI يَجب أن يَتحدث مع Application Services (case_service)، ليس Repos مباشرة.
- النتيجة: UI يَعرف عن schema.

### 5.2 `ui/redesign/import_window.py`

```python
from modules import cases_db, column_meta_db, mapping_db
```

UI للـ import يَصل إلى Repos مباشرة.

### 5.3 `ui/redesign/import_issue_inspector.py`

```python
from modules import cases_db, column_meta_db
```

### 5.4 `ui/redesign/table_widget.py`

```python
from modules import cases_db, column_meta_db
```

التابل widget يَقرأ مباشرة من DB.

### 5.5 `ui/common_actions.py`

```python
from modules import cases_db, history_db
```

helper functions للـ UI تَأخذ writes مباشرة.

### 5.6 `ui/settings_window.py`

```python
from modules import settings_db, status_db, column_meta_db
```

Settings UI يَقرأ/يَكتب على Repos مباشرة (غير مَشروع لـ status_db و column_meta_db).

### 5.7 `ui/first_run_dialog.py`

```python
from modules import database
```

Wizard أول-تشغيل يَستخدم database.initialize. مَشروع.

---

## 6. الـ Pattern العام للكسر

```
UI (main_window.py:reload_table)
  ↓
cases_db.get_all_with_status(scope=...)
  ↓
sqlite3 query
```

بدلاً من:

```
UI (main_window.py:reload_table)
  ↓
case_service.get_dashboard_data(...)  ← مَفقود
  ↓
cases_db.get_all_with_status(...)
  ↓
sqlite3 query
```

> **التداعيات**:
> - استبدال UI = إعادة كتابة كل الـ DB calls.
> - تَخصيص client mode (RPC proxies) = monkey-patch sys.modules.
> - الـ business logic يَتسرَّب إلى UI (validation rules، computed fields).

---

## 7. الـ stats

| Consumer Group | عدد الملفات | حجم الاستهلاك |
|-----------------|-------------|----------------|
| Lifecycle (main) | 1 | متوسط |
| Server RPC | 2 | كثيف جداً |
| UI (مع redesign) | 7+ | كثيف — كسر حدود |

---

## 8. ملاحظات على الـ pattern

### 8.1 لماذا UI يَصل مباشرة؟
- legacy: قبل مفهوم الـ scope والـ dynamic columns، UI كان أبسط.
- لا Application Services layer.
- الـ "case_service" موجود لكنه partial.

### 8.2 لماذا client mode يَعمل أصلاً؟
عبر `_RemoteModule` proxy:
- `sys.modules['modules.cases_db'] = api_client._RemoteModule('cases_db')`.
- UI يَستورد `cases_db.insert_case` → فعلياً يَستدعي RPC.
- monkey-patch ذكي لكنه هش.

### 8.3 الـ ALTER TABLE من UI
في `column_meta_db.add_column`:
- يَفعَل ALTER TABLE cases ADD COLUMN ....
- يُستَدعى من Settings UI.
- UI تَستطيع تَغيير schema!

---

## 9. الخلاصة

- main.py = استهلاك مَشروع للـ Lifecycle.
- server/rpc_app.py = كثيف لكن مَشروع كـ communication boundary.
- ui/* = كسور حدود واضحة، 7+ ملفات تَصِل لـ Repos مباشرة.
- الـ pattern الحالي يَجعَل client mode يَعمل عبر monkey-patch (`_RemoteModule`).
- UI تَستطيع تَغيير schema (ALTER TABLE عبر column_meta_db).
- لا Application Services layer واضحة بين UI والـ Repos.
