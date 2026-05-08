# 12 — Boundary Violations (Communication)

## 1. الغرض

تَجميع كل كسور الحدود التي تَخص Communication.

## 2. الفكرة الأساسية

`IDEA.md` + `00_INITIAL_LAYER_MAP.md` يُحَدِّدان Communication كـ:
> "تتولى نقل الطلبات والاستجابات بين الواجهة والمنطق والمكونات الخارجية، عبر عقود واضحة وآمنة."
> "ما لا تفعله: حساب القواعد، تخزين دائم بقاعدة البيانات، أو تفسير المعنى الدلالي للبيانات."

الواقع الحالي يُخالف في عدة مَواقع.

## 3. الكسور المُكتَشَفة

### 3.1 `rpc_app.py` ← Domain modules (الكسر الأكبر)

**الموقع**: `server/rpc_app.py:46+`:
```python
from utils import rpc_types, write_lock as wl
# ... lazy imports of cases_db, settings_db, column_meta_db, mapping_db,
#     status_db, history_db, import_writer, import_validator, excel_importer,
#     excel_exporter, case_service, logic, database
```

**الكسر**: Communication ← Domain (R9-1 explicitly logic, others implicit).

**الأثر**:
- 12 modules hardcoded في WHITELISTED_MODULES.
- Adding new module = code change في rpc_app.
- `rpc_app` يَعرف schema (notification_dead_letter table for change_log).
- changes في domain signatures تَكسر rpc_app dispatch.

**الحالة في future**: مرشح للحسم في `future/`. عقد/وسيط واضح بين Communication وDomain. الشكل التنفيذي مَفتوح.

### 3.2 `api_client.py` ← Domain modules

**الموقع**: `modules/api_client.py:2130-2141`:
```python
PROXY_MODULES = ['cases_db', 'history_db', 'column_meta_db', 'mapping_db',
                 'settings_db', 'status_db', 'import_writer', 'case_service',
                 'import_validator', 'excel_importer', 'logic']
```

**الكسر**: api_client يَعرف 12 domain modules بـ name.

**الأثر**:
- Adding domain module = api_client code change.
- F-038 pre-bound classes = api_client imports domain types directly.

**الحالة في future**: مرشح للحسم في `future/`. شكل proxy mechanism مَفتوح.

### 3.3 `api_client` ← `app_state` (ContextVar)

**الموقع**: `_maybe_inject_scope` reads `app_state.get_active_scope()`.

**الكسر**: Communication يَعرف عن domain ContextVar.

**الأثر**: defense-in-depth pattern. الـ primary path = X-Caller-Scope header.

**الحالة في future**: مرشح. شكل context propagation مَفتوح.

### 3.4 `rpc_app` يَكتب SQL مباشرة (change_log)

**الموقع**: `server/rpc_app.py:~2479` (Batch 06 / Snake.md 3.15):
```python
conn.execute('INSERT INTO change_log (seq, kind, monotonic_ts, payload) VALUES (?, ?, ?, ?)', ...)
```

**الكسر**: Communication يَكتب SQL مباشرة (schema awareness).

**الأثر**:
- BL state (change_log) في DB = good.
- BL writes SQL directly = bad for boundaries.

**الحالة في future**: مرشح. مَلكية الـ change_log persistence مَفتوحة.

### 3.5 `scheduler` ← `rpc_app` (R5-4 heartbeat)

**الموقع**: `modules/scheduler.py:441-443`:
```python
from server import rpc_app
rpc_app.record_change('heartbeat', {...})
```

**الكسر**: scheduler (orchestration) يَستهلك rpc_app (transport).

**الأثر**: tight coupling. scheduler يَفترض server-mode فقط.

**الحالة في future**: مرشح. هل heartbeat يَكون scheduler concern أم transport concern؟

### 3.6 `scheduler` ← UI (`tray.show_balloon`)

**الموقع**: `modules/scheduler.py:131-142`:
```python
from modules import tray
tray.show_balloon(...)  # على circuit breaker open
```

**الكسر**: scheduler (orchestration) يَستهلك UI directly.

**الأثر**: scheduler-UI coupling. لو UI framework يَتَغَيَّر → scheduler يَنكسر.

**الحالة في future**: مرشح. show_balloon قد يَكون subscriber للـ event_bus بدلاً من direct call.

### 3.7 `event_bus` ← PyQt6 directly

**الموقع**: `utils/event_bus.py:19-20`:
```python
from PyQt6.QtCore import QObject, QMetaObject, Qt, Q_ARG, pyqtSlot
from PyQt6.QtWidgets import QWidget
```

**الكسر**: Communication infrastructure ← UI framework.

**الأثر**:
- F-01 marshaller = Qt-bound.
- لو UI framework يَتَغَيَّر → wholesale rewrite.
- testing requires QApplication.

**الحالة في future**: مرشح. شكل cross-thread marshalling مَفتوح.

### 3.8 `change_listener` ← `api_client` + `event_bus`

**الموقع**: `utils/change_listener.py`:
```python
from modules import api_client
from utils import event_bus
```

**الكسر**: change_listener bridges transport (api_client) + local pub/sub (event_bus).

**الأثر**: acceptable لأنه دور المُشَرِّع. Communication infrastructure consumes Communication infrastructure.

### 3.9 `server_watchdog` ← UI (QTimer)

**الموقع**: `utils/server_watchdog.py`:
```python
from PyQt6.QtCore import QTimer
```

**الكسر**: watchdog uses Qt timer.

**الأثر**: Qt coupling. test fallback creates unparented timer.

**الحالة في future**: مرشح. شكل scheduling mechanism مَفتوح.

### 3.10 `rpc_types` ← Domain modules

**الموقع**: `utils/rpc_types.py:9+`:
```python
from modules.case_service import FileSpec, SaveResult
from modules.import_writer import WriteResult
from modules.import_validator import ImportReport, WarningItem
from utils.deadline_status import DeadlineStatus
```

**الكسر**: Communication codec يَستورد domain types.

**الأثر**: shared types crossing layer boundary. Required for class identity (R2-2).

**الحالة في future**: مرشح. هل types يَكونون مَملوكين Communication، Domain، أم shared layer?

### 3.11 `secret_store` ← `helpers.BASE_DIR`

**الموقع**: `utils/secret_store.py`:
```python
from utils.helpers import BASE_DIR  # for entropy file path
```

**الكسر**: secret_store cross-cutting يَعرف عن file path infrastructure.

**الأثر**: acceptable cross-cutting.

### 3.12 `tls_cert` ← `app_config.update_atomic`

**الموقع**: `utils/tls_cert.py`:
```python
from utils import app_config
app_config.update_atomic(...)
```

**الكسر**: Communication writes config.

**الأثر**: acceptable. F-29 race-free pattern.

### 3.13 `lan_discovery` standalone (clean)
**الكسر**: لا.
**الأثر**: pure stdlib + json. Role model.

### 3.14 `circuit_breaker` standalone (clean)
**الكسر**: لا.
**الأثر**: pure threading + time. Role model.

### 3.15 `invite` standalone (clean)
**الكسر**: لا direct app module imports.
**الأثر**: pure utility + hashlib + hmac + json. Role model للـ encoding utilities.

### 3.16 `cutover_verify` ← sqlite3 directly
**الموقع**: `server/cutover_verify.py`:
```python
import sqlite3
conn = sqlite3.connect(db_path)
```

**الكسر**: bypasses Repository layer.

**الأثر**: acceptable لأنه audit tool external. لكن schema-coupled.

### 3.17 `upload_staging` ← `path_safety` + `app_config`

**الموقع**: `utils/upload_staging.py`:
```python
from utils.path_safety import sanitize_user_filename, UnsafeFilenameError, assert_inside
from utils.app_config import staging_paths, ...
```

**الكسر**: Communication infrastructure → cross-cutting utils.

**الأثر**: acceptable cross-cutting.

### 3.18 `api_client` ← `upload_staging`

**الموقع**: `modules/api_client.py`:
```python
from utils import upload_staging
upload_staging.stage_for_upload(...)
```

**الكسر**: transport-layer integration with file-staging concern.

**الأثر**:
- file staging coupled إلى single-call file-bearing RPCs (F-4 strategy A).
- لو staging mechanism يَتَغَيَّر → api_client.

**الحالة في future**: مرشح. شكل file transfer integration مَفتوح.

### 3.19 `rpc_app` يَنشُر events محلياً

**الموقع**: `server/rpc_app.py`:
```python
event_bus.publish(NOTIFICATION_DROPPED, ...)
event_bus.publish(AUDIT_LOG_FAILURE, ...)
```

**الكسر**: server endpoint يَنشُر events تَستهلكها UI (في standalone mode).

**الأثر**: acceptable cross-cutting في standalone. server-only mode = clients يَتَلَقَّون عبر /changes.

### 3.20 `launcher` ← `write_lock` + `app_state.unfreeze_active_scope`

**الموقع**: `server/launcher.py`:
- imports `write_lock` for drain probe.
- imports `app_state.unfreeze_active_scope` for SRV-08 cleanup.

**الكسر**: launcher (transport orchestration) يَعرف عن domain ContextVar + cross-cutting lock.

**الأثر**: acceptable cross-cutting لأنها lifecycle concerns.

### 3.21 `scheduler` ← `database.optimize_database`

**الموقع**: `modules/scheduler.py`:
```python
from modules import database
database.optimize_database()  # weekly VACUUM
```

**الكسر**: scheduler يَعرف DB internals.

**الأثر**: acceptable. operational maintenance.

### 3.22 `scheduler` ← `file_manager`

**الموقع**: `modules/scheduler.py`:
```python
from modules import file_manager
file_manager.delete_case_folder(...)  # purge_deletions
file_manager.cleanup_orphaned_folders()
```

**الكسر**: scheduler ← file management concern.

**الأثر**: cross-cutting integration. acceptable.

### 3.23 `rpc_app` ← `app_state` ContextVars

**الموقع**: `server/rpc_app.py`:
```python
app_state.current_user = ...  # R4-8
app_state.current_ip = ...
app_state.current_scope = ...  # R7-1
```

**الكسر**: Communication writes to domain ContextVar.

**الأثر**: required for downstream layer (DB access scope-aware). acceptable cross-cutting.

### 3.24 `rpc_app` ← `database.VALID_SCOPES`

**الموقع**: `server/rpc_app.py`:
```python
from modules.database import VALID_SCOPES
if scope not in VALID_SCOPES:
    raise HTTPException(400, ...)
```

**الكسر**: Communication validates against domain enum.

**الأثر**: F-003 fail-closed scope validation. necessary for security boundary.

## 4. كسور هيكلية إضافية

### 4.1 Communication كـ "fat layer"
3 ملفات > 2,000 سطر (rpc_app، api_client، upload_staging).
2 ملفات > 1,000 سطر (scheduler، launcher).
Total ~14,609 سطر across 16 files.

### 4.2 Module-level globals across files
- rpc_app: ~15 globals.
- api_client: ~12 globals.
- scheduler: ~20 globals.
- upload_staging: ~10 globals.
- event_bus: 5 globals.
- secret_store: 3 globals.
- launcher: 3 globals.

Testing requires extensive setup/teardown.

### 4.3 Hidden cross-layer contracts
- F-001 lock ordering (write_lock → cycle_lock → ... → database._lock).
- F-014 token revocation cache invalidation timing.
- F-024 endpoint check ordering.
- F-001 _persisted_seq vs _change_seq cursor invariant.
- F-022 sole blessed entry-producer.
- error.md #23 persist-first atomicity.
- Batch 06 / Snake.md 3.10 epoch UUID.
- F-011 heartbeat-as-mitigation (NOT correctness).

### 4.4 Multiple ad-hoc rate limit buckets
- Per-IP rate (rpc_app).
- Per-token rate (rpc_app).
- Idempotency cache (rpc_app).
- Presence (rpc_app).
- Invite decode (invite).
- Listener reschedule (scheduler).
- LAN discovery probe (lan_discovery).

7 separate token-bucket-style state machines. لو reused = simplify.

### 4.5 Multiple lock instances
- rpc_app: ~10 locks.
- api_client: 1 lock.
- scheduler: ~5 locks.
- upload_staging: ~5 locks.
- secret_store: 2 locks.
- circuit_breaker: 1 lock.

~25 locks across Communication. lock-ordering analysis required.

### 4.6 Hardcoded thresholds (15+ across files)
- 64 MB body cap، 30 RPS، 1h idem TTL، 5s write-lock، 30 days retention.
- 0.5/1.5/4.5s retry، 60s default timeout، 600s excel.
- 5/300s circuit breaker.
- 2/30/5s watchdog.
- 60s heartbeat.
- 10/0.5s staging promote/grace.

### 4.7 No type-safety on wire
- rpc_types tagged dicts = runtime-checked.
- Schema drift = WARNING (not error).

## 5. ملخّص الجدول

| الكسر | الاتجاه | الخطورة | تقرير | الحالة في future |
|-------|---------|---------|------|---------------------|
| rpc_app ← 12 domain modules | Communication ← Domain | عالية | 02 | مرشح للحسم — عقد/وسيط واضح |
| api_client ← 12 domain modules | Communication ← Domain | عالية | 03 | مرشح — proxy mechanism مَفتوح |
| api_client ← app_state ContextVar | Communication ← Domain | متوسطة | 03 | مرشح — context propagation |
| rpc_app writes change_log SQL | Communication ← Engine | متوسطة | 02 | مرشح — مَلكية مَفتوحة |
| scheduler ← rpc_app heartbeat | Orchestration ← Transport | متوسطة | 05 | مرشح — concern allocation |
| scheduler ← UI tray | Orchestration ← UI | عالية | 05 | مرشح — events vs direct call |
| event_bus ← PyQt6 directly | Infrastructure ← UI framework | عالية | 04 | مرشح — marshalling abstraction |
| change_listener ← api_client + event_bus | Communication ← Communication | منخفضة | 04 | acceptable bridge |
| server_watchdog ← QTimer | Communication ← UI framework | متوسطة | 09 | مرشح — scheduling mechanism |
| rpc_types ← domain types | Communication ← Domain | متوسطة | 10 | مرشح — types ownership |
| secret_store ← helpers.BASE_DIR | Communication ← cross-cutting | منخفضة | 08 | acceptable |
| tls_cert ← app_config.update_atomic | Communication ← config | منخفضة | 08 | acceptable (F-29) |
| lan_discovery standalone | clean | — | 09 | role model |
| circuit_breaker standalone | clean | — | 05 | role model |
| invite standalone | clean | — | 08 | role model |
| cutover_verify ← sqlite3 | Audit-tool ← Engine | منخفضة | 07 | acceptable |
| upload_staging ← cross-cutting utils | Communication ← cross-cutting | منخفضة | 06 | acceptable |
| api_client ← upload_staging | Transport ← file-staging | متوسطة | 03+06 | مرشح — integration shape |
| rpc_app publishes events | Communication ← cross-cutting | منخفضة | 02 | acceptable |
| launcher ← write_lock + app_state | Communication ← cross-cutting | منخفضة | 07 | acceptable |
| scheduler ← database.optimize | Orchestration ← Engine | منخفضة | 05 | acceptable maintenance |
| scheduler ← file_manager | Orchestration ← file mgmt | منخفضة | 05 | acceptable |
| rpc_app ← app_state ContextVars | Communication ← Domain | منخفضة | 02 | acceptable |
| rpc_app ← database.VALID_SCOPES | Communication ← Domain | منخفضة | 02 | acceptable (F-003) |

## 6. ما يَعمل بشكل صحيح

### 6.1 `lan_discovery` = clean role model
no app module imports. pure stdlib + json. role model للـ network utilities.

### 6.2 `circuit_breaker` = clean state machine
threading + time + logging. role model للـ standalone primitives.

### 6.3 `invite` = clean codec
hashlib + hmac + base64. role model للـ encoding utilities.

### 6.4 `cutover_verify` = clean read-only audit
sqlite3 + csv. role model للـ standalone tools.

### 6.5 `event_bus` cross-thread marshalling
F-01 pattern is solid (despite Qt coupling).

### 6.6 `api_client` atomic snapshot pattern (F-18)
Tests pinned. invariant clear.

### 6.7 `secret_store` 3-tier dispatch
Self-describing prefixes — clean degradation.

### 6.8 `rpc_app` constant-time auth (SRV-TIMING)
Security primitive done right.

## 7. ملاحظات للمستقبل

### 7.1 الـ Closure (للـ future)
الـ communication/future مَفتوح. الـ candidates للـ refactor (لا قرارات):
1. عقد/وسيط واضح بين Communication وDomain (RPC dispatch، event publishing).
2. فَك Communication ← UI framework dependencies (event_bus، watchdog).
3. مَلكية مُسْتَقِلَّة لـ change_log persistence.
4. توحيد rate-limit buckets (7 separate state machines).
5. توحيد hardcoded thresholds (config injection).
6. type safety على wire format.
7. الحفاظ على lan_discovery + circuit_breaker + invite purity.

> الشكل التنفيذي **مَفتوح للنقاش**. كاتب `future/` يُقَرِّر.

### 7.2 ما يَنتقل سلوكياً (الضمانات، لا الشكل)

- 3-mode architecture (standalone/server/client).
- Bearer + scope + user authentication chain.
- Cert fingerprint pinning.
- Long-poll change_log with epoch UUID.
- Persist-first atomicity.
- Strong refs for handlers.
- Atomic file staging + heartbeat protection.
- Circuit breaker dual-clock.
- F-014 cache invalidation على token rotation.
- Idempotency-aware retry.
- Lock ordering invariant.
- Constant-time auth.
- Per-IP + per-token rate limits.
- Body size + JSON pathology caps.
- Function allowlist explicit.
- Safe exception forwarding.
- Atomic snapshot pattern.
- Session.headers immutability.
- F-01 main-thread marshalling.
- Lambda + local-function rejection.

### 7.3 ما لا يَنتقل بشكله الحالي

- 14,609-line distributed implementation across 16 files.
- Module-level globals across most files.
- 12-module proxy registration hardcoded.
- 12-module WHITELISTED_MODULES hardcoded.
- sys.modules monkey-patching.
- Direct PyQt6 dependency في event_bus + server_watchdog.
- 7 separate rate-limit bucket implementations.
- 25+ locks across files (lock-ordering analysis required).
- Schema awareness في rpc_app (change_log SQL).
- scheduler → tray UI coupling.
- scheduler → rpc_app R5-4 coupling.
- Hidden cross-layer contracts (F-001، F-014، F-022، error.md #23).
- Hardcoded thresholds (15+).
- POST_RPC_EVENTS dict (currently empty — sometimes-used surface).
- F-25 deprecation date hardcoded في invite.
- text-matching fallback في classification (upload_staging).
