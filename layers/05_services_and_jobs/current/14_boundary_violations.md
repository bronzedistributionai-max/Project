# 14 — Boundary Violations (Services & Jobs)

## 1. الغرض

تَجميع كل كسور الحدود التي تَخص Services & Jobs.

## 2. الفكرة الأساسية

`IDEA.md` + `00_INITIAL_LAYER_MAP.md` يُحَدِّدان Services & Jobs كـ:
> "تنفّذ العمليات المركّبة في التطبيق مثل الإشعارات، الجدولة، الاستيراد، التصدير، وإدارة الملفات."
> "ما لا تفعله: عرض، تخزين مباشر، أو إنشاء قواعد عمل جديدة خارج طبقة Business Logic."

الواقع الحالي يُخالف في عدة مَواقع.

## 3. الكسور المُكتَشَفة

### 3.1 scheduler ← UI (`tray.show_balloon`)

**الموقع**: `scheduler.py:131-142`:
```python
from modules import tray
tray.show_balloon(...)  # على circuit breaker open
```

**الكسر**: Service (orchestration) يَستهلك UI directly.

**الأثر**:
- scheduler-UI coupling.
- لو UI framework يَتَغَيَّر → scheduler يَنكسر.

**الحالة في future**: مرشح للحسم في `future/`. show_balloon قد يَكون subscriber للـ event_bus بدلاً من direct call. الشكل التنفيذي مَفتوح.

### 3.2 scheduler ← rpc_app (R5-4 heartbeat)

**الموقع**: `scheduler.py:441-443`:
```python
from server import rpc_app
rpc_app.record_change('heartbeat', {...})
```

**الكسر**: Service يَستهلك Communication directly.

**الأثر**:
- tight coupling.
- scheduler يَفترض server-mode فقط.

**الحالة في future**: مرشح للحسم. هل heartbeat يَكون scheduler concern أم transport concern؟

### 3.3 notifier ← UI (PyQt6 directly)

**الموقع**: `notifier.py`:
```python
from PyQt6.QtWidgets import QDialog
```

**الكسر**: Service يُنشِئ UI components directly.

**الأثر**:
- modal dialog = UI concern. service-UI coupling.
- مَلكية مُشْتَرَكة (Service dispatch + UI display).

**الحالة في future**: مرشح. شكل modal dispatch مَفتوح (QDialog vs toast vs system notification).

### 3.4 import_writer ← database (Engine direct)

**الموقع**: `import_writer.py`:
```python
from modules import database
conn = database.get_connection()
conn.execute("BEGIN IMMEDIATE")
```

**الكسر**: Service يَكتب SQL مباشرة (bypasses Repository).

**الأثر**:
- Service يَملك schema awareness.
- SQL مَنطوق محلياً.

**الحالة في future**: مرشح. شكل atomicity (transaction manager vs saga vs CRDT) مَفتوح.

### 3.5 case_service ← cases_db + history_db + column_meta_db (Repository)

**الموقع**: `case_service.py`:
```python
from modules import cases_db, history_db, column_meta_db
```

**الكسر**: Service يَستهلك multiple repositories.

**الأثر**:
- acceptable لأنه orchestration of writes.
- لكن coupling عالي.

**الحالة في future**: مرشح. تَجميع repositories في abstraction أو DI = open.

### 3.6 case_service ← event_bus (publishes)

**الموقع**: `case_service.py`:
```python
from utils import event_bus
event_bus.publish(Events.CASE_ADDED, ...)
```

**الكسر**: Service ينشُر events.

**الأثر**: acceptable cross-cutting.

### 3.7 import_writer publishes events (KNOWN: caller does it)

**الموقع**: `import_writer.py:1209-1212`:
**KNOWN LIMITATION**: Events.IMPORT_COMPLETED NOT published here. Caller responsible.

**الكسر**: Cross-layer guarantee (hidden contract).

**الحالة في future**: مرشح. تَوزيع publish responsibility.

### 3.8 scheduler ← logic.run_check_cycle (BL)

**الموقع**: `scheduler.py`:
```python
from modules import logic
logic.run_check_cycle(notification_queue)
```

**الكسر**: Service يَستدعي BL directly.

**الأثر**: acceptable لأنها orchestration. BL يُقَرِّر "مَن"، scheduler يُقَرِّر "متى".

### 3.9 scheduler ← upload_staging + file_manager

**الموقع**: `scheduler.py`:
- imports upload_staging.cleanup_orphans (R4-7).
- imports file_manager.delete_case_folder، cleanup_orphaned_folders (Patch 1 #20).

**الكسر**: Service ← Service (cross-service integration).

**الأثر**: acceptable لأنها coordination layer.

### 3.10 scheduler ← database.optimize_database

**الموقع**: `scheduler.py:472`:
```python
from modules import database
database.optimize_database()
```

**الكسر**: Service يَعرف DB internals.

**الأثر**: acceptable maintenance.

### 3.11 scheduler ← cases_db.purge_old_deletions + get_all_ids_including_tombstoned

**الموقع**: `scheduler.py:651-674`.

**الكسر**: Service ← Repository.

**الأثر**: acceptable لأنها cross-layer atomic purge (Patch 1 #20).

### 3.12 scheduler ← history_db.cleanup_old_records

**الموقع**: `scheduler.py:494`.

**الكسر**: Service ← Repository.

**الأثر**: acceptable maintenance.

### 3.13 import_writer ← cases_db._ALLOWED_CASE_FIELDS (private)

**الموقع**: `import_writer.py`:
```python
from modules.cases_db import _ALLOWED_CASE_FIELDS
```

**الكسر**: Service يَستهلك private API.

**الأثر**: leaky abstraction.

**الحالة في future**: مرشح. shape of validation API مَفتوح.

### 3.14 import_writer ← settings_db.get_int

**الموقع**: `import_writer.py`:
```python
from modules import settings_db
batch_size = settings_db.get_int(IMPORT_BATCH_SIZE, 1000)
```

**الكسر**: Service يَقرأ settings directly.

**الأثر**: acceptable cross-cutting.

### 3.15 case_service / import_writer / excel_exporter ← column_meta_db.get_column_for_role_safe

**الموقع**: multiple files.

**الكسر**: Services يَعرفون column_role concept (domain).

**الأثر**: required for scope-aware operation. acceptable.

### 3.16 file_manager → utils.files_root + path_safety

**الموقع**: `file_manager.py`:
```python
from utils.files_root import get
from utils.path_safety import sanitize_user_filename, ...
```

**الكسر**: cross-cutting consumption. acceptable.

### 3.17 upload_staging integrated في api_client (Communication)

**الموقع**: `modules/api_client.py`:
```python
from utils import upload_staging
upload_staging.stage_for_upload(...)
```

**الكسر**: Service consumed by Communication.

**الأثر**:
- مَلكية مُشْتَرَكة.
- transport-level concern coupled with file-staging service.

**الحالة في future**: مرشح. شكل integration مَفتوح.

### 3.18 excel_exporter / ical_exporter ← cases_db / column_meta_db (lazy imports)

**الموقع**: lazy imports في export functions.

**الكسر**: Services ← Repositories.

**الأثر**: acceptable read-only consumption.

### 3.19 KNOWN LIMITATION: assumed proxy install (excel_exporter)

**الموقع**: `excel_exporter.py:283-288`:
"assumes cases_db and column_meta_db proxy installation complete before export invoked".

**الكسر**: cross-layer assumption (api_client monkey-patch timing).

**الحالة في future**: مرشح. أمان proxy install.

### 3.20 notifier ← column_meta_db (per-row scope resolution)

**الموقع**: `notifier.py`:
```python
mapping = column_meta_db.get_essential_mapping(scope=case_scope)
```

**الكسر**: Service ← Repository.

**الأثر**: required for cross-workspace cases (F-006). acceptable.

### 3.21 notifier ← history_db.log

**الموقع**: action logging.

**الكسر**: Service ← Repository.

**الأثر**: acceptable audit.

### 3.22 scheduler/services ← logic exceptions

**الموقع**: catches AuthenticationError (Batch 10).

**الكسر**: Service yields to BL exception types.

**الأثر**: acceptable.

### 3.23 KNOWN LIMITATION: heartbeat-as-mitigation tripwire (upload_staging)

**الموقع**: `upload_staging.py:1701-1707`:
"Heartbeat is cleanup-race MITIGATION، NOT correctness invariant. Any future bypass MUST inherit heartbeat."

**الكسر**: invariant غير enforceable بـ static analysis.

**الحالة في future**: مرشح. شكل heartbeat / lock service / reference-counted cleanup مَفتوح.

## 4. كسور هيكلية إضافية

### 4.1 Services as "fat layer"
- 4 ملفات > 700 سطر (scheduler 1405، upload_staging 2095، import_writer 1214، import_validator 853).
- Total ~5,400 lines في 4 files.
- mixes scheduling + import + file ops + observability.

### 4.2 Module-level globals across files
- scheduler: ~20 globals.
- upload_staging: ~10 globals.
- file_manager: 2 (folder cache + lock).
- notifier: 4 (root، callback، active_window، lock).
- case_service: 0.
- import pipeline: minimal.

Testing requires extensive setup/teardown.

### 4.3 Hidden cross-layer contracts
- F-12 main-thread atomic_reset_notified.
- R3-5 backup write_lock prohibition (comment-only).
- R5-4 heartbeat scheduler→rpc_app.
- F-014 reconciliation post-purge.
- F-017 generation guard between validate + write.
- F-018 tombstone AND deleted_at IS NULL.
- F-021 batched file column writes.
- F-022 real version read.
- F-011 heartbeat-as-mitigation (KNOWN LIMITATION).
- IW-01 deferred meta on zero-row commit.
- KNOWN LIMITATION: caller publishes IMPORT_COMPLETED.

### 4.4 Multiple ad-hoc retry/backoff
- scheduler: reschedule budget + decay (5 + 1/hour).
- file_manager: SMB retry (3 × 0.2/0.4/0.8).
- upload_staging: SMB retry (3 × 0.1/0.3).
- excel_exporter: replace retry (3 × 0.1/0.2/0.4).
- ical_exporter: replace retry (3 × 0.1/0.2/0.3).
- import_writer: FTS5 trigger retry (1 retry).

### 4.5 Multiple lock instances
- scheduler: ~5 locks.
- upload_staging: ~5 locks.
- file_manager: 1 (folder cache).
- notifier: 1 (active_window).
- case_service: 0.
- import pipeline: minimal.

~15 locks across Services. lock-ordering analysis required cross-file.

### 4.6 Hardcoded thresholds (15+)
- 5 failures / 300s breaker.
- 7260s suspend detect.
- 20%/5% disk warn/critical.
- 30 days soft-delete retention.
- 50 files per case.
- 50 MB file size.
- 100 MB folder size.
- 240 chars path length.
- 5 sequential probes + uuid.
- 300s orphan age guard.
- 75 octets RFC 5545 line fold.
- -P1D VALARM trigger.
- 500 MB import memory budget.
- 1000 default batch size.
- 200,000 max rows.
- 500ms promotion grace.
- 60s heartbeat interval.
- 100 pending orphans cap.
- 45s drain min age.

### 4.7 No type-safety on file operations
- raw paths كـ strings.
- لا compile-time validation للـ FileSpec kind values.

## 5. ملخّص الجدول

| الكسر | الاتجاه | الخطورة | تقرير | الحالة في future |
|-------|---------|---------|------|---------------------|
| scheduler ← UI tray | Service ← UI | عالية | 02 | مرشح — events vs direct call |
| scheduler ← rpc_app heartbeat | Service ← Communication | عالية | 02 | مرشح — concern allocation |
| notifier ← PyQt6 (QDialog) | Service ← UI framework | عالية | 04 | مرشح — modal dispatch مفتوح |
| import_writer ← database (Engine direct) | Service ← Engine | متوسطة-عالية | 08 | مرشح — atomicity mechanism |
| case_service ← multiple Repos | Service ← Repository | متوسطة | 05 | مرشح — DI / abstraction |
| case_service publishes events | acceptable cross-cutting | منخفضة | 05 | acceptable |
| import_writer caller publishes | hidden contract | متوسطة | 08 | مرشح — publish responsibility |
| scheduler ← BL (logic.run_check_cycle) | acceptable | منخفضة | 02 | acceptable orchestration |
| scheduler ← Services (upload_staging، file_manager) | Service ← Service | منخفضة | 02 | acceptable coordination |
| scheduler ← cases_db / history_db / database | Service ← Repository | منخفضة | 02 | acceptable maintenance |
| import_writer ← cases_db._ALLOWED_CASE_FIELDS (private) | leaky abstraction | متوسطة | 08 | مرشح — validation API |
| Services ← settings_db | cross-cutting | منخفضة | multiple | acceptable |
| Services ← column_meta_db | Service ← Repository | منخفضة | multiple | acceptable (scope-aware) |
| file_manager ← utils.files_root + path_safety | cross-cutting | منخفضة | 11 | acceptable |
| upload_staging consumed by Communication | shared ownership | متوسطة | 12 | مرشح — integration shape |
| excel_exporter / ical_exporter ← Repos (lazy) | Service ← Repository | منخفضة | 09،10 | acceptable read-only |
| KNOWN: proxy install timing (excel_exporter) | cross-layer assumption | متوسطة | 09 | مرشح |
| notifier ← column_meta_db (F-006) | Service ← Repository | منخفضة | 04 | acceptable scope-aware |
| notifier ← history_db | Service ← Repository | منخفضة | 04 | acceptable audit |
| services catch AuthenticationError | acceptable | منخفضة | multiple | acceptable |
| KNOWN: heartbeat-as-mitigation (upload_staging) | tripwire | متوسطة | 12 | مرشح — heartbeat mechanism |

## 6. ما يَعمل بشكل صحيح

### 6.1 circuit_breaker = clean primitive
pure threading + time + logging. role model.

### 6.2 excel_importer = ZERO project imports
pandas + openpyxl only. role model للـ utility services.

### 6.3 import_validator = no DB writes
pure validation. role model.

### 6.4 ical_exporter = clean utility
column_meta_db + date_utils only.

### 6.5 case_service = no module-level globals
clean dependency injection style.

### 6.6 file_manager = no DB
file ops only.

### 6.7 atomic write patterns
- excel_exporter / ical_exporter / file_manager / upload_staging / import_writer all use tmp + replace + retry.

### 6.8 SMB retry pattern reusable
3-attempt × exponential backoff شائع cross-services.

## 7. ملاحظات للمستقبل

### 7.1 الـ Closure (للـ future)
الـ services_and_jobs/future مَفتوح. الـ candidates للـ refactor (لا قرارات):
1. فَك Service ← UI direct calls (notifier، tray).
2. تَوحيد cross-service retry/backoff primitives.
3. إعادة توزيع service-Repo coupling (DI / abstraction).
4. تَحديد ownership للـ heartbeat-as-mitigation tripwire.
5. تَحديد ownership لـ R5-4 heartbeat (scheduler vs Communication).
6. توحيد hardcoded thresholds (config injection).
7. الحفاظ على circuit_breaker + excel_importer + import_validator + ical_exporter purity.

> الشكل التنفيذي **مَفتوح للنقاش**. كاتب `future/` يُقَرِّر.

### 7.2 ما يَنتقل سلوكياً (الضمانات، لا الشكل)

documented في 20.

### 7.3 ما لا يَنتقل بشكله الحالي

documented في 20.
