# 22 — UI ↔ Data Layer Consumption (Boundary Reality)

## 1. الغرض

تَجميع كل المواضع التي UI يَستهلك Repositories مباشرة + توضيح الـ pattern + الـ client-mode contract.

## 2. الفكرة الأساسية

**القاعدة المعمارية**: UI يَجب أن يَتحدّث مع Application Services، ليس Repositories.
**الواقع الحالي**: 7+ ملفات UI تَستورد cases_db، history_db، column_meta_db، file_manager، settings_db، status_db، mapping_db مباشرة.

هذا **كسر حدود متَجَذِّر** — وُثِّق في تقرير 19 من Database/current/. هنا نَجمَع التَفاصيل من زاوية UI.

## 3. السلوكيات الموجودة

### 3.1 الملفات التي تَستهلك Repos مباشرة

| الملف | Repos المُسْتَورَدة | الـ ops الرئيسية |
|------|-------------------|------------------|
| `ui/redesign/main_window.py` | cases_db، history_db، file_manager | get_filtered، count_cases، delete_case، logging |
| `ui/redesign/import_window.py` | column_meta_db، mapping_db | get_allowed_fields، save_all (mapping)، get_essential_mapping |
| `ui/redesign/import_issue_inspector.py` | (uses utils.rpc_types، not repos directly) | — |
| `ui/redesign/record_form.py` | cases_db، column_meta_db، file_manager، status_db، case_service | insert_case، update_case، get_all (cols)، get_all (statuses)، attach_files |
| `ui/redesign/table_widget.py` | (passed data من main_window — لا direct repo imports) | — |
| `ui/common_actions.py` | cases_db، history_db، column_meta_db | delete_case، delete_cases_batch، count_cases |
| `ui/settings_window.py` | database، settings_db | settings reads/writes، backup/restore، column_meta dispatch |
| `ui/history_window.py` | history_db، settings_db | get_all، get_by_case، get_today |
| `ui/status_manager.py` | status_db | get_all، add، update، delete |
| `ui/redesign/sidebar.py` | (لا — events فقط) | — |
| `ui/redesign/filter_popup.py` | cases_db (via main_window mediation typically) | get_distinct_column_values |

### 3.2 Patterns

#### (أ) Direct CRUD
```python
case_id = cases_db.insert_case(fields)
cases_db.update_case(case_id, fields, original_version)
cases_db.delete_case(case_id)
```

#### (ب) Direct query
```python
rows = cases_db.get_filtered(filters, scope=scope, limit=limit)
distinct = cases_db.get_distinct_column_values(col, scope=scope)
```

#### (ج) Audit logging
```python
history_db.log(case_id, field_name, old, new, ChangeType.UPDATE)
```

#### (د) Schema mutation
```python
column_meta_db.add_column(...)
column_meta_db.set_essential_role(...)
column_meta_db.delete_column(...)
```

UI **يُغَيِّر schema** — كسر حدود قوي.

#### (هـ) Lifecycle ops
```python
database.close_all()
database.restore_from_backup(path)
database.reopen()
```

settings_window يَلمس Engine lifecycle.

### 3.3 Client mode contract (`_RemoteModule` proxy)

في client mode، `main.py:_install_rpc_proxies_if_client` يَحلّ محل `sys.modules`:

```python
sys.modules['modules.cases_db'] = api_client._RemoteModule('cases_db')
sys.modules['modules.column_meta_db'] = api_client._RemoteModule('column_meta_db')
# ... كذلك history_db، settings_db، إلخ.
```

النتيجة:
- `from modules import cases_db` في UI → يَحصل على proxy.
- `cases_db.insert_case(...)` → RPC call إلى server.
- transparent للـ caller (تقريباً).

### 3.4 الـ Subtlety: `from modules import cases_db` يَجب أن يَكون **بعد** proxy install

لو UI يَستورد `cases_db` قبل main.py يُثَبِّت proxy:
- يَحصل على real module.
- `cases_db.insert_case` → real DB call → fails في client mode (لا local DB).

`main.py` يُنادي `_install_rpc_proxies_if_client()` **عند module-load time** قبل أي UI import. الـ contract حساس — توضيح في `_install_rpc_proxies_if_client` docstring.

### 3.5 dataclass imports من utils.rpc_types (F-038)

```python
# في import_issue_inspector.py
from utils.rpc_types import ImportReport, WarningItem  # NOT from import_validator
```

السبب: `import_validator` proxied في client mode → `WarningItem` يَكون proxy callable، not dataclass → `isinstance(WarningItem)` يَفشل.
`utils.rpc_types` يَحوي pure dataclasses بدون proxy wrapping.

نفس النَمط في `record_form.py`:
```python
from utils.rpc_types import FileSpec, SaveResult
```

## 4. القواعد والضمانات

### 4.1 client mode = transparent UI
UI لا يَعرف لو يَتعامل مع real module أو proxy. الـ same code paths.

### 4.2 lazy imports في كثير من المواضع
بعض UI files تَستورد `from modules import X` في top-level. أخرى lazy داخل دوال. الـ lazy version أأمن للـ proxy install timing — لكن inconsistent.

### 4.3 dataclass imports من rpc_types ضرورية للـ client mode
F-038 invariant. أي dataclass تُسْتَخدَم كـ constructor (FileSpec(...)) أو في isinstance يَجب أن يُسْتَورَد من rpc_types.

### 4.4 schema mutation من UI
column_meta_db.add_column يَفعَل `ALTER TABLE cases`. UI تَملك صلاحية تَغيير schema. هذا قَرار معماري متَعَمَّد لكنه كسر حدود.

### 4.5 Lifecycle ops محدودة
settings_window فقط يَستخدم database lifecycle ops (close_all/restore/reopen). main_window لا يَستخدم.

## 5. الحالات الخاصة والـ edge cases

### 5.1 server unreachable في client mode
`cases_db.get_filtered(...)` → RPC timeout → `requests.exceptions` → wrapped في DatabaseError → UI shows error toast.

### 5.2 read on stale cache
`column_meta_db` له cache. UI قد يَرى old metadata. F-017 atomic snapshot يَحمي import path. لكن main_window's table headers قد تَكون stale لـ ms قليلة.

### 5.3 user يُغَيِّر column meta مع form مفتوحة
record_form built من column_meta. لو column يَتغيَّر بعد form يَفتح، form لا تُحَدَّث (gap موثَّق في تقرير 13).

### 5.4 cross-mode dataclass import خاطئ
لو developer يَستورد `from import_validator import WarningItem`:
- standalone: works.
- client: `WarningItem(...)` → proxy callable invokes RPC → fails أو يَكون wrong shape.
- F-038 fix: استورد من rpc_types.

### 5.5 lazy vs top-level import
top-level: يَلتقط الـ proxy install timing بدقة (لو install بَعد import → real module بدلاً من proxy).
lazy: في كل call، يَقرأ من sys.modules → الأحدث.

## 6. المشاكل أو التعقيدات

### 6.1 7+ files يَستهلكون repos مباشرة
كل واحد يَنفسه يُحاول حماية client mode عبر lazy imports. inconsistent.

### 6.2 UI يَملك صلاحيات schema
`add_column`، `set_essential_role`، `delete_column` كلها تُسْتَدعَى من UI. لا layer يَفلتر.

### 6.3 الـ duplicate validation
record_form يُفعَل `_validate_fields`، cases_db يُعَيِّد validate في `_validate_case_fields`، DB له CHECK constraints. 3 layers of validation.

### 6.4 Service layer (case_service) شبه مَفقودة
`record_form` يَستورد case_service لكن أيضاً يَستورد cases_db مباشرة. mixed pattern.

### 6.5 No interface — direct module dependency
لا abstraction (Protocol، ABC). UI hard-coupled إلى module imports.

## 7. الكسور الحدودية (الجمع الكامل)

| اتجاه الكسر | عدد المواضع | الخطورة |
|------------|-------------|---------|
| UI → cases_db | ~7 ملفات | عالية |
| UI → history_db | ~4 ملفات | عالية |
| UI → column_meta_db | ~5 ملفات | عالية |
| UI → settings_db | ~3 ملفات | متوسطة |
| UI → status_db | ~2 ملفات | متوسطة |
| UI → file_manager | ~3 ملفات | متوسطة |
| UI → mapping_db | ~1 ملف | منخفضة |
| UI → database (Engine) | settings_window فقط | متوسطة (lifecycle) |

**الخلاصة**: UI ← Repositories مباشرة في **كل windows القاعدية**. الـ Application Services layer غائبة فعلياً (موجود `case_service` لكنه partial).

## 8. الدليل المختصر

- 7+ UI files تَستورد repos.
- proxy install في `main.py:_install_rpc_proxies_if_client`.
- F-038 dataclass imports من `utils/rpc_types`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Transparent client/server mode** للـ UI.
- **Cross-mode dataclass imports** من rpc_types pattern.
- **Read paths fast** (client cache + server query).
- **Write paths atomic** (server transaction guards).

### 9.2 ما لا يَجب نسخه (الـ anti-pattern الأكبر)
- **UI ← Repository direct coupling**.
- **`_RemoteModule` monkey-patch** sys.modules.
- **Schema mutation من UI**.
- **Duplicate validation** عبر 3 layers.
- **Lazy import as workaround** للـ proxy install timing.
- **Lifecycle ops من settings_window** (close_all، restore_from_backup).

### 9.3 الـ open questions
- Application Services layer كاملة (case_service يَتوسع لـ كل operations)؟
- UI يَتحدّث عبر service interface (Protocol/ABC)؟
- client mode عبر service-aware proxies (لا monkey-patch sys.modules)؟
- schema mutation API منفصل (admin-only، ليس من user UI)؟
