# 18 — Consumers من داخل `modules/`

> **النطاق**: من يَستهلك Database layer من داخل `modules/` (نفس الـ folder)؟
> **المنهج**: Grep مباشر على imports.

---

## 1. الـ Consumers المُكتَشَفة

| Module | يَستورد من |
|--------|-----------|
| `modules/import_writer.py` | `database.is_fts_error`, `database.rebuild_fts_index`, `cases_db._ALLOWED_CASE_FIELDS` |
| `modules/import_validator.py` | `cases_db`, `column_meta_db`, `settings_db` |
| `modules/logic.py` | `cases_db`, `settings_db`, `write_lock` |
| `modules/scheduler.py` | `logic`, `settings_db`, `write_lock` (transitively) |
| `modules/case_service.py` | `cases_db`, `file_manager`, `history_db` |
| `modules/notifier.py` | `cases_db`, `history_db`, `settings_db` |
| `modules/file_manager.py` | (لا direct DB — يَستهلك file system) |
| `modules/excel_importer.py` | `column_meta_db` (للـ allowed fields) |
| `modules/excel_exporter.py` | `cases_db`, `column_meta_db` |
| `modules/ical_exporter.py` | `cases_db` |
| `modules/api_client.py` | يُغلِّف Repos كـ RPC proxies (ليس استهلاكاً فعلياً) |

---

## 2. تفاصيل الاستهلاك

### 2.1 `import_writer.py`

```python
from modules.database import is_fts_error as _is_fts_error, rebuild_fts_index
from modules.cases_db import _ALLOWED_CASE_FIELDS as _get_allowed_fields_fn
```

- يَستخدم `is_fts_error` لتمييز FTS exceptions في الـ batch import.
- يَستخدم `rebuild_fts_index` بعد import كبير.
- يَستخدم whitelist (function alias).
- يَفعَل INSERT مباشرة على `cases` عبر `get_connection()` (skipping cases_db.insert_case للأداء).

### 2.2 `import_validator.py`

Pre-flight validation قبل import:
- يَفحص duplicates ضد `cases_db.get_all_keys`.
- يَستخدم `column_meta_db.get_essential_mapping` لـ deadline column.
- يَقرأ `settings_db` لـ thresholds.

### 2.3 `logic.py`

**Domain logic** يَستهلك Repos. هذا **كسر حدود معماري**:
- يَستورد `cases_db` للـ `atomic_reset_notified`.
- يَستورد `settings_db` للـ thresholds + caching.
- يَأخذ `cases_db.acquire_cycle_lock()` في `run_check_cycle`.

> **توثَّق في تقرير 20** كـ boundary violation.

### 2.4 `scheduler.py`

```python
from modules import logic, settings_db
```
- يَستهلك logic (الذي بدوره يَستهلك Repos).
- يَستهلك settings_db لـ history_retention_days.
- يَأخذ write_lock في `cleanup_old_records` cron.

### 2.5 `case_service.py`

Application service — يُنَسِّق:
- `cases_db.insert_case`، `update_case`، `delete_case`.
- `file_manager` لإدارة attachments.
- `history_db.log` للـ audit.

```python
from modules import cases_db, file_manager, history_db
```

### 2.6 `notifier.py`

- يَقرأ من `cases_db.get_all_with_status` للـ candidates.
- يَستدعي `cases_db.mark_notified_batch` بعد الإرسال.
- يَستدعي `history_db.log_notification`.
- يَقرأ thresholds من `settings_db`.

### 2.7 `excel_importer.py` / `excel_exporter.py` / `ical_exporter.py`

- importer: يَستخدم whitelist من column_meta_db.
- exporter: يَستخدم cases_db.get_all_with_status لـ data، column_meta_db لـ headers.
- ical: مماثل.

### 2.8 `api_client.py`

```python
class _RemoteModule:
    """Replaces a real module in sys.modules with a proxy that calls RPC."""
```

- في client mode، يُحَلّ محل cases_db، settings_db، إلخ في sys.modules.
- العميل يَستورد `cases_db.insert_case` لكنه فعلاً يَستدعي RPC.
- ليس consumer فعلي للـ DB، لكن يُمَوّه على cases_db API.

---

## 3. ملاحظات على هذه الاستهلاكات

### 3.1 logic ← Repos (anti-pattern)
الـ Domain layer يَجب ألاّ يَعرف عن Persistence. لكن `logic.py` يَستورد cases_db و settings_db. هذا **كسر حدود واضح** — يُفصَّل في 20.

### 3.2 case_service ← Repos (مقبول)
Application Services تَستهلك Repositories طبيعياً. هذا الاتجاه الصحيح.

### 3.3 import_writer skips cases_db.insert_case
للأداء، import_writer يَكتب مباشرة على `cases` عبر `get_connection()`. يَتجاوز:
- whitelist validation (لكن يَستخدم same allowed fields).
- normalize/validate (يَفعَل بنفسه).
- fts_retry orchestration.

> هذا يَخلق duplication بين import_writer و cases_db.

### 3.4 scheduler ← logic ← cases_db (transitive)
scheduler يُمَرِّر عبر logic ليَصل إلى cases_db. سلسلة طويلة.

### 3.5 الـ file_manager exception
`file_manager.py` لا يَستهلك DB. يَتعامل مع filesystem فقط. case_service يُنَسِّق بين DB و filesystem.

---

## 4. الخلاصة

- 8+ ملفات داخل `modules/` تَستهلك DB layer.
- استهلاكات **سليمة**: case_service، notifier، import_validator، importers/exporters.
- استهلاكات **مكسورة**: logic.py (Domain يَعتمد على Repos).
- استهلاك **خاص**: api_client (proxy installer، ليس consumer).
- import_writer يَتجاوز cases_db.insert_case للأداء — duplication.
